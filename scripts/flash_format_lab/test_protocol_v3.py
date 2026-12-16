"""Flash 协议 V3（显式类型 + 正文短ID约束）的离线开发测试。

运行::

    .venv/bin/python -m pytest scripts/flash_format_lab/test_protocol_v3.py -q

边界：纯内存、合成 prompt/compact/payload，不联网、不调模型、不读账本、不写
生产 data，也不回放或修补历史真实失败输出。V3 只改提示首行与协议版本；
解码器保持原样——horizon 为 null 仍被拒绝，正文里的 e1 也不会被自动改写。
"""

import copy
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(HERE))

import preflight  # noqa: E402
import protocol as wire_protocol  # noqa: E402
import runner  # noqa: E402
from marketpilot.news_intelligence import QUICK_PROMPT, validate_quick_result  # noqa: E402
from marketpilot.quick_wire import QuickWireError  # noqa: E402

V3 = 'flash-format-lab:v3-explicit-types-and-aliases'
V2 = 'flash-format-lab:v2-object-pass-through'
REASON = '影响程度中性，需进一步核实确认。'
SLOTS = ['event_id', 'direction', 'magnitude', 'reason', 'horizon']


# ---------------------------------------------------------------- 合成输入
def _compact():
    return {
        'ticker': 'NVDA',
        'instrument': {'asset_type': 'company'},
        'events': [
            {'event_id': 'EVENT-A', 'title': 't1', 'excerpt': 'e1', 'published_at': None,
             'verification': 'v', 'matched_scope': 'company', 'source_primary': True,
             'user_material': False, 'time_precision': 'minute'},
            {'event_id': 'EVENT-B', 'title': 't2', 'excerpt': 'e2', 'published_at': None,
             'verification': 'v', 'matched_scope': 'company', 'source_primary': True,
             'user_material': False, 'time_precision': 'minute'},
        ],
    }


EVENTS = [{'event_id': 'EVENT-A'}, {'event_id': 'EVENT-B'}]


def _build(variant, compact=None):
    return wire_protocol.build_messages(QUICK_PROMPT, compact or _compact(), variant)


def _system(variant):
    return _build(variant)[0][0]['content']


def _array_payload(labels, horizon):
    return {
        'summary': '合成摘要',
        'stock_impacts': [
            [labels[0], 'mixed', 'medium', REASON, horizon],
            [labels[1], 'uncertain', 'unknown', REASON, horizon],
        ],
        'facts': [],
        'scenarios': [],
        'limitations': ['合成测试'],
    }


def _object_payload(horizon):
    return {
        'summary': '合成摘要',
        'stock_impacts': [
            {'event_id': 'EVENT-A', 'direction': 'mixed', 'magnitude': 'medium',
             'reason': REASON, 'horizon': horizon},
            {'event_id': 'EVENT-B', 'direction': 'uncertain', 'magnitude': 'unknown',
             'reason': REASON, 'horizon': horizon},
        ],
        'facts': [],
        'scenarios': [],
        'limitations': ['合成测试'],
    }


# ---------------------------------------------------------------- 版本与契约
def test_protocol_version_is_v3_and_not_v2():
    assert wire_protocol.PROTOCOL_VERSION == V3
    assert wire_protocol.PROTOCOL_VERSION != V2


def test_runtime_contract_carries_v3_and_stale_v2_contract_is_rejected():
    live = runner.runtime_contract()
    assert live['protocol_version'] == V3
    assert preflight.check_contract({'runtime_contract': live}, live) == {'legacy': False}

    stale = dict(live)
    stale['protocol_version'] = V2
    with pytest.raises(preflight.PreflightError) as caught:
        preflight.check_contract({'runtime_contract': stale}, live)
    assert caught.value.code == 'contract_protocol_version'
    assert caught.value.field == 'protocol_version'


# ---------------------------------------------------------------- 首行与尾规则
def test_baseline_system_is_production_prompt_verbatim():
    system = _system('baseline')
    assert system == QUICK_PROMPT


@pytest.mark.parametrize('variant', wire_protocol.VARIANTS)
def test_tail_after_first_newline_is_byte_identical(variant):
    system = _system(variant)
    head, separator, tail = QUICK_PROMPT.partition('\n')
    assert separator == '\n'
    assert system.split('\n', 1)[1] == tail
    assert system.count('\n') == QUICK_PROMPT.count('\n')
    assert system.startswith(system.split('\n', 1)[0])


@pytest.mark.parametrize('variant', ['arrays_only', 'ids_and_arrays'])
def test_array_type_constraint_only_replaces_the_array_segment(variant):
    system = _system(variant)
    head = system.split('\n', 1)[0]
    assert wire_protocol.IMPACT_ARRAY_SEGMENT in head
    assert wire_protocol.IMPACT_OBJECT_SEGMENT not in head
    assert 'horizon必须为字符串' in head
    assert '未知填unknown' in head
    assert '不得为null' in head


@pytest.mark.parametrize('variant', ['baseline', 'ids_only'])
def test_object_description_is_untouched_for_non_array_variants(variant):
    system = _system(variant)
    head = system.split('\n', 1)[0]
    assert wire_protocol.IMPACT_OBJECT_SEGMENT in head
    assert '不得为null' not in head
    assert wire_protocol.IMPACT_ARRAY_SEGMENT not in system


@pytest.mark.parametrize('variant', ['ids_only', 'ids_and_arrays'])
def test_short_id_constraints_only_in_short_id_variants(variant):
    head = _system(variant).split('\n', 1)[0]
    assert wire_protocol.SHORT_ID_REFERENCE_SENTENCE in head
    assert wire_protocol.SHORT_ID_BODY_SENTENCE in head
    assert 'summary/reason/claim/pathway/confirmation/limitations' in head


@pytest.mark.parametrize('variant', ['baseline', 'arrays_only'])
def test_no_short_id_sentence_without_short_ids(variant):
    system = _system(variant)
    assert wire_protocol.SHORT_ID_REFERENCE_SENTENCE not in system
    assert wire_protocol.SHORT_ID_BODY_SENTENCE not in system


def test_five_slot_names_are_unchanged():
    inside = wire_protocol.IMPACT_ARRAY_SEGMENT.split('[', 1)[1].split(']', 1)[0]
    assert inside.split(',') == SLOTS
    # 只有类型/取值说明，没有新增槽位或改变顺序
    assert wire_protocol.IMPACT_ARRAY_SEGMENT.count('；') == 2
    assert wire_protocol.IMPACT_OBJECT_SEGMENT.count('horizon；') == 1


# ---------------------------------------------------------------- 输入不变
@pytest.mark.parametrize('variant', wire_protocol.VARIANTS)
def test_compact_input_is_not_mutated_or_reused(variant):
    compact = _compact()
    snapshot = copy.deepcopy(compact)
    messages, refs = _build(variant, compact)
    assert compact == snapshot
    assert refs == ('EVENT-A', 'EVENT-B')
    user = json.loads(messages[1]['content'])
    assert set(user) == set(compact)
    assert user['ticker'] == compact['ticker']
    assert user['instrument'] == compact['instrument']
    short = variant in ('ids_only', 'ids_and_arrays')
    labels = ['e1', 'e2'] if short else ['EVENT-A', 'EVENT-B']
    assert [e['event_id'] for e in user['events']] == labels
    for index, (sent, source) in enumerate(zip(user['events'], compact['events'])):
        expected = dict(source)
        if short:
            expected['event_id'] = labels[index]
        assert sent == expected


def test_user_payload_is_format_independent():
    baseline = _build('baseline')[0][1]['content']
    arrays_only = _build('arrays_only')[0][1]['content']
    ids_only = _build('ids_only')[0][1]['content']
    ids_and_arrays = _build('ids_and_arrays')[0][1]['content']
    assert baseline == arrays_only
    assert ids_only == ids_and_arrays
    assert baseline != ids_only


# ---------------------------------------------------------------- 解码器原样
def test_bad_combined_horizon_null_is_still_rejected_everywhere():
    payload = _array_payload(['e1', 'e2'], None)
    snapshot = copy.deepcopy(payload)
    with pytest.raises(QuickWireError):
        wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'ids_and_arrays')
    assert payload == snapshot

    # 原业务校验器对同一形状的 null horizon 也拒绝
    with pytest.raises(ValueError):
        validate_quick_result(_object_payload(None), EVENTS)


def test_legal_unknown_horizon_fixture_roundtrips_and_validates():
    payload = _array_payload(['e1', 'e2'], 'unknown')
    snapshot = copy.deepcopy(payload)
    decoded = wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'ids_and_arrays')
    assert payload == snapshot
    assert [p['event_id'] for p in decoded['stock_impacts']] == ['EVENT-A', 'EVENT-B']
    assert {p['horizon'] for p in decoded['stock_impacts']} == {'unknown'}
    report = validate_quick_result(decoded, EVENTS)
    assert [p.event_id for p in report.stock_impacts] == ['EVENT-A', 'EVENT-B']


def test_body_short_ids_are_not_rewritten_by_decode():
    payload = _array_payload(['e1', 'e2'], '一周内')
    payload['summary'] = 'e1 摘要原样保留'
    payload['stock_impacts'][0][3] = 'e1 影响仍在正文，' + REASON
    payload['limitations'] = ['e2 未核实']
    decoded = wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'ids_and_arrays')
    assert decoded['summary'] == 'e1 摘要原样保留'
    assert decoded['stock_impacts'][0]['reason'].startswith('e1 影响仍在正文，')
    assert decoded['limitations'] == ['e2 未核实']


@pytest.mark.parametrize('label', [0, True, 1.0, 'e0', 'e3', 'E1', 'e01', '', None])
def test_illegal_short_id_still_rejected(label):
    payload = _array_payload([label, 'e2'], '一周内')
    with pytest.raises(QuickWireError):
        wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'ids_and_arrays')


def test_duplicate_short_id_still_rejected():
    payload = _array_payload(['e1', 'e1'], '一周内')
    with pytest.raises(QuickWireError):
        wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'ids_and_arrays')


@pytest.mark.parametrize('label', [0, True, 'EVENT-C', 'EVENT-A '])
def test_illegal_full_id_still_rejected(label):
    payload = _object_payload('一周内')
    payload['stock_impacts'][0]['event_id'] = label
    with pytest.raises(QuickWireError):
        wire_protocol.decode_output(payload, ('EVENT-A', 'EVENT-B'), 'baseline')
