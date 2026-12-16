"""纯离线预检：在配置/余额/预算/模型调用之前拒绝计划与代码漂移。

本模块只用标准库，不 import ``runner``（避免循环依赖），也不联网、不读配置、
不写任何文件。调用方（``runner``）负责传入：

- ``contract``：当前进程实际加载的运行时契约（提示/协议/报告 schema/执行文件摘要）；
- ``schedule``：按当前代码重建的预期槽位序列；
- ``limits``：模型、purpose、费用与阶段常量。

本模块只做比较与结构校验，返回稳定 ``code``/``field`` 错误。通过的语义是
"结构与版本一致"，**不是**语义正确、质量通过或实验结论成立。

稳定错误码（``PreflightError.code``，括号内为 ``field`` 示例）：

- ``legacy_contract_missing`` (runtime_contract)：旧计划没有运行时契约；
- ``contract_schema_mismatch`` / ``contract_prompt_sha256`` / ``contract_prompt_version``
  / ``contract_wire_version`` / ``contract_protocol_version`` / ``contract_report_schema_sha256``
  / ``contract_files_missing`` / ``contract_file_drift``（``files.protocol.py``）；
- ``frozen_mismatch`` / ``frozen_hash_mismatch`` / ``groups_count`` / ``groups_duplicate`` /
  ``groups_order`` / ``group_event_count`` / ``event_ids_invalid`` / ``group_hash_mismatch``；
- ``unknown_phase`` / ``phase_mismatch`` / ``candidate_invalid`` / ``candidate_mismatch`` //
  ``variants_mismatch`` / ``calls_planned_mismatch`` / ``probe_gate_mismatch``；
- ``schedule_slot_invalid`` / ``schedule_slot_count`` / ``schedule_duplicate`` /
  ``schedule_unknown_group`` / ``schedule_unknown_variant`` / ``schedule_order`` /
  ``schedule_round_mismatch`` / ``schedule_group_mismatch`` / ``schedule_variant_mismatch`` /
  ``schedule_probe_mismatch``；
- ``model_mismatch`` / ``purpose_mismatch`` / ``max_tokens_mismatch`` /
  ``temperature_invalid`` / ``thinking_mismatch`` / ``response_format_mismatch`` /
  ``cap_mismatch`` / ``production_changes_mismatch``。

所有错误只带字段名与稳定码，不回显提示正文、事件正文或任何凭据。
"""

import hashlib
import json

CONTRACT_SCHEMA = 'flash-format-lab-runtime-contract:v1'
CONTRACT_FIELDS = (
    'prompt_sha256',
    'prompt_version',
    'wire_version',
    'protocol_version',
    'report_schema_sha256',
)
PHASES = ('screen', 'confirm')
MAX_GROUP_EVENTS = 6
GROUPS_EXPECTED = 7
MAX_ID_LENGTH = 80


class PreflightError(RuntimeError):
    """固定、无值的预检失败；``code``/``field`` 供调用方稳定匹配。"""

    def __init__(self, code, field=''):
        self.code = code
        self.field = field
        RuntimeError.__init__(self, code + (':' + field if field else ''))

    def as_dict(self):
        return {'code': self.code, 'field': self.field}


def fail(code, field=''):
    raise PreflightError(code, field)


def digest(value):
    """与 ``runner.digest`` 逐字节一致：排序键、保留中文、默认分隔符。"""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _exact_str(value):
    return type(value) is str and bool(value.strip())


def _stdlib_refs(refs):
    """``protocol.validate_refs`` 同一规则的纯标准库兜底（1..6 唯一非空精确字符串）。"""
    if not isinstance(refs, (list, tuple)):
        raise ValueError('reference mapping must be a sequence')
    items = tuple(refs)
    if not 1 <= len(items) <= MAX_GROUP_EVENTS:
        raise ValueError('reference count out of range')
    seen = set()
    for item in items:
        if type(item) is not str:
            raise ValueError('reference identifier must be an exact string')
        if not item.strip() or len(item) > MAX_ID_LENGTH:
            raise ValueError('invalid reference identifier')
        if item in seen:
            raise ValueError('duplicate reference identifier')
        seen.add(item)
    return items


# ---------------------------------------------------------------- 运行时契约
def check_contract(plan, contract, *, allow_legacy=False):
    """比较计划里冻结的契约与当前实际加载的契约。

    ``allow_legacy`` 只用于旧计划的 dry-run 估价：缺少契约时返回
    ``{'legacy': True}`` 而不拒绝；``--execute`` 等收费路径必须传 False。
    """
    declared = plan.get('runtime_contract') if isinstance(plan, dict) else None
    if declared is None:
        if allow_legacy:
            return {'legacy': True}
        fail('legacy_contract_missing', 'runtime_contract')
    if not isinstance(declared, dict):
        fail('contract_schema_mismatch', 'runtime_contract')
    if declared.get('schema') != CONTRACT_SCHEMA:
        fail('contract_schema_mismatch', 'runtime_contract.schema')
    if not isinstance(contract, dict) or contract.get('schema') != CONTRACT_SCHEMA:
        fail('contract_schema_mismatch', 'runtime_contract')
    for key in CONTRACT_FIELDS:
        value = declared.get(key)
        if not _exact_str(value):
            fail('contract_' + key, key)
        if value != contract.get(key):
            fail('contract_' + key, key)
    files = declared.get('files')
    live = contract.get('files')
    if not isinstance(files, dict) or not isinstance(live, dict) or not live or set(files) != set(live):
        fail('contract_files_missing', 'files')
    for name in sorted(live):
        if not _exact_str(files.get(name)):
            fail('contract_file_drift', 'files.' + name)
        if files[name] != live[name]:
            fail('contract_file_drift', 'files.' + name)
    return {'legacy': False}


# ---------------------------------------------------------------- 冻结输入
def check_frozen(plan, frozen, validate_refs=None):
    """校验冻结输入：整体 hash、7 个唯一组、每组 1..6 个唯一精确事件ID、组 hash。

    返回冻结组列表（顺序即预期 schedule 的组顺序）。``validate_refs`` 由调用方
    传入 ``protocol.validate_refs`` 以复用同一严格类型规则；缺省用等价兜底。
    """
    if not isinstance(frozen, dict):
        fail('frozen_mismatch', 'frozen-input')
    if digest(frozen) != plan.get('frozen_sha256'):
        fail('frozen_hash_mismatch', 'frozen_sha256')
    groups = frozen.get('groups')
    if not isinstance(groups, list) or len(groups) != GROUPS_EXPECTED:
        fail('groups_count', 'frozen.groups')
    names = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            fail('groups_count', 'frozen.groups[%d]' % index)
        name = group.get('name')
        if not _exact_str(name):
            fail('groups_count', 'frozen.groups[%d].name' % index)
        names.append(name)
    if len(set(names)) != GROUPS_EXPECTED:
        fail('groups_duplicate', 'frozen.groups')
    hashes = plan.get('group_hashes')
    if not isinstance(hashes, dict):
        fail('group_hash_mismatch', 'group_hashes')
    checker = validate_refs or _stdlib_refs
    for index, group in enumerate(groups):
        # 错误只带固定索引路径：组名/事件ID属于用户材料，不能回显进 code/field。
        field = 'frozen.groups[%d]' % index
        events = group.get('events')
        if not isinstance(events, list) or not 1 <= len(events) <= MAX_GROUP_EVENTS:
            fail('group_event_count', field + '.events')
        ids = []
        for event_index, event in enumerate(events):
            if not isinstance(event, dict) or 'event_id' not in event:
                fail('event_ids_invalid', field + '.events[%d]' % event_index)
            ids.append(event['event_id'])
        try:
            checked = tuple(checker(ids))
        except ValueError:
            fail('event_ids_invalid', field + '.events')
        if list(checked) != ids:
            fail('event_ids_invalid', field + '.events')
        if hashes.get(group['name']) != digest(events):
            fail('group_hash_mismatch', 'group_hashes[%d]' % index)
    if names != plan.get('groups'):
        fail('groups_order', 'groups')
    return groups


# ---------------------------------------------------------------- 计划与槽位
def _slot_tuple(slot):
    return (slot['slot'], slot['round'], slot['group'], slot['variant'], bool(slot.get('probe')))


def check_schedule(plan, groups, schedule, variants):
    """逐槽比对：数量、重复、未知组/格式、顺序、轮次、probe 标记。

    ``schedule`` 是调用方按当前代码重建的预期序列；顺序不同即拒绝，不做重排。
    """
    declared = plan.get('schedule')
    if not isinstance(declared, list):
        fail('schedule_slot_invalid', 'schedule')
    names = {group['name'] for group in groups}
    expected = [_slot_tuple(slot) for slot in schedule]
    actual = []
    for index, slot in enumerate(declared):
        field = 'schedule[%d]' % index
        if not isinstance(slot, dict):
            fail('schedule_slot_invalid', field)
        for key in ('slot', 'round', 'group', 'variant'):
            if key not in slot:
                fail('schedule_slot_invalid', field + '.' + key)
        if type(slot['group']) is not str or slot['group'] not in names:
            fail('schedule_unknown_group', field + '.group')
        if slot['variant'] not in variants:
            fail('schedule_unknown_variant', field + '.variant')
        if type(slot['slot']) is not int or type(slot['round']) is not int:
            fail('schedule_slot_invalid', field)
        if type(slot.get('probe', False)) is not bool:
            fail('schedule_slot_invalid', field + '.probe')
        actual.append(_slot_tuple(slot))
    if len(actual) != len(expected):
        fail('schedule_slot_count', 'schedule')
    if len(set(actual)) != len(actual):
        fail('schedule_duplicate', 'schedule')
    for index, (want, got) in enumerate(zip(expected, actual)):
        if want == got:
            continue
        field = 'schedule[%d]' % index
        if got[0] != want[0]:
            fail('schedule_order', field + '.slot')
        if got[1] != want[1]:
            fail('schedule_round_mismatch', field + '.round')
        if got[2] != want[2]:
            fail('schedule_group_mismatch', field + '.group')
        if got[3] != want[3]:
            fail('schedule_variant_mismatch', field + '.variant')
        fail('schedule_probe_mismatch', field + '.probe')


def check_limits(plan, limits):
    """模型、purpose、输出上限、temperature、thinking、response_format、cap、生产标志。"""
    if plan.get('model') != limits['model']:
        fail('model_mismatch', 'model')
    if plan.get('purpose') != limits['purpose']:
        fail('purpose_mismatch', 'purpose')
    if type(plan.get('max_tokens')) is not int or plan['max_tokens'] != limits['max_tokens']:
        fail('max_tokens_mismatch', 'max_tokens')
    temperature = plan.get('temperature')
    if type(temperature) is not float or temperature != limits['temperature']:
        fail('temperature_invalid', 'temperature')
    if plan.get('thinking') != limits['thinking']:
        fail('thinking_mismatch', 'thinking')
    if plan.get('response_format') != limits['response_format']:
        fail('response_format_mismatch', 'response_format')
    if plan.get('cap_cny') != limits['cap_cny']:
        fail('cap_mismatch', 'cap_cny')
    if plan.get('production_changes') is not False:
        fail('production_changes_mismatch', 'production_changes')


def check_plan(plan, groups, schedule, *, phase, candidate, limits):
    """阶段/候选/声明计数 + 槽位 + 费用参数。"""
    if phase not in PHASES:
        fail('unknown_phase', 'phase')
    if plan.get('phase') != phase:
        fail('phase_mismatch', 'phase')
    if plan.get('variants') != limits['variants']:
        fail('variants_mismatch', 'variants')
    expected_probe = limits['probe_gate_after'] if phase == 'screen' else None
    if plan.get('probe_gate_after') != expected_probe:
        fail('probe_gate_mismatch', 'probe_gate_after')
    if type(plan.get('calls_planned')) is not int or plan['calls_planned'] != len(schedule):
        fail('calls_planned_mismatch', 'calls_planned')
    if phase == 'confirm':
        if candidate not in limits['variants'] or candidate == 'baseline':
            fail('candidate_invalid', 'candidate')
        if plan.get('candidate') != candidate:
            fail('candidate_mismatch', 'candidate')
    check_schedule(plan, groups, schedule, limits['variants'])
    check_limits(plan, limits)
