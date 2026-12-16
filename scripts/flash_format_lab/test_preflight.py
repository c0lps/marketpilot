"""预检、CLI 接线与 confirm 运行时契约的开发测试。

运行::

    .venv/bin/python -m pytest scripts/flash_format_lab/test_lab.py scripts/flash_format_lab/test_preflight.py -q

边界：只经 ``runner.preflight_cli`` / ``runner.main`` / ``runner.preflight_verify`` /
``runner.execute_phase``，全部落在 ``tmp_path``；模型调用一律 ``httpx.MockTransport`` +
合成 key + 临时账本，不联网、不读真实配置、不碰生产 data，也不跑 ``--execute`` 真实计费。
本文件不重写 runner，只复用 ``test_lab`` 的夹具与 helper。
"""

import asyncio
import copy
import io
import json
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(HERE))

import preflight as pf  # noqa: E402
import runner  # noqa: E402
import test_lab as lab  # noqa: E402

MARKER = 'syntheticsecret-marker-9f4c'
CANDIDATE = 'ids_only'


# ---------------------------------------------------------------- 共用小工具
def _load(out):
    return (json.loads((out / 'plan.json').read_text()),
            json.loads((out / 'frozen-input.json').read_text()))


def _rehash(plan, frozen):
    """冻结内容被测试改动后，同步计划里的整体/组 hash，好让错误落在目标检查上。"""
    plan['frozen_sha256'] = runner.digest(frozen)
    plan['group_hashes'] = {g['name']: runner.digest(g['events']) for g in frozen['groups']}


def _expect(plan, frozen, code, field=None, *, phase='screen', candidate=None, allow_legacy=False):
    with pytest.raises(runner.LabError) as caught:
        runner.preflight_verify(plan, frozen, phase=phase, candidate=candidate,
                                allow_legacy=allow_legacy)
    error = caught.value
    assert error.code == code, (error.code, str(error))
    if field is not None:
        assert error.field == field, (error.field, code)
    return error


def _ledger_rows(ledger):
    with sqlite3.connect(str(ledger / 'cache.sqlite3')) as db:
        return [tuple(row) for row in db.execute(
            'SELECT day,status,reserved,settled FROM llm_budget_ledger ORDER BY created')]


def _forbid_provider(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError('preflight must reject before config/balance/LLM/Store/budget')

    for name in ('llm_config', 'balance', 'LLM', 'Store', 'LLMBudget'):
        monkeypatch.setattr(runner, name, boom)


def _run_main(capsys, argv):
    code = 0
    try:
        runner.main(argv)
    except SystemExit as error:
        code = error.code if isinstance(error.code, int) else 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out.strip().splitlines()[-1]) if captured.out.strip() else None
    return code, payload, captured


def _screen_ready(out, plan, frozen):
    runner.write_json(out / 'screen.json', {
        'schema': 'flash-format-lab-phase:v1', 'phase': 'screen', 'status': 'finished',
        'stop_reason': 'sequence_done', 'candidate': None,
        'samples': lab._screen_rows(frozen['groups'], lab._screen_lat()),
    })


def _capture_confirm(tmp_path, monkeypatch, candidate=CANDIDATE):
    """走真实 ``runner.confirm`` 入口，只把最后的模型执行层替身捕获，用于契约单测。"""
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    _screen_ready(out, plan, frozen)
    captured = {}

    async def fake_execute(out_arg, ledger_arg, phase, *, execute, candidate=None,
                           plan=None, frozen=None, stdin=None):
        captured.update(plan=plan, frozen=frozen, candidate=candidate, execute=execute)
        return {'status': 'captured', 'phase': phase, 'candidate': candidate}

    monkeypatch.setattr(runner, 'execute_phase', fake_execute)
    summary = runner.confirm(str(out), str(tmp_path / 'ledger-unused'), candidate, execute=True)
    assert summary['status'] == 'captured'
    return out, plan, frozen, captured


# ---------------------------------------------------------------- 正常契约
def test_preflight_ok_screen(tmp_path):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    result = runner.preflight_verify(plan, frozen, phase='screen')
    assert result['ok'] is True
    assert result['legacy'] is False
    assert result['groups'] == 7
    assert result['calls_planned'] == 56
    assert result['probe_gate_after'] == 4
    assert result['semantic_verified'] is False
    assert result['checks'] == ['contract', 'frozen', 'groups', 'schedule', 'limits']


def test_confirm_plan_copies_contract_and_variants(tmp_path, monkeypatch):
    out, plan, frozen, captured = _capture_confirm(tmp_path, monkeypatch)
    confirm_plan = captured['plan']
    assert captured['candidate'] == CANDIDATE
    assert confirm_plan['phase'] == 'confirm'
    assert confirm_plan['candidate'] == CANDIDATE
    assert confirm_plan['variants'] == plan['variants']
    assert confirm_plan['runtime_contract'] == plan['runtime_contract']
    assert confirm_plan['runtime_contract'] is not plan['runtime_contract']
    assert confirm_plan['frozen_sha256'] == plan['frozen_sha256']
    assert confirm_plan['calls_planned'] == 42
    assert len(confirm_plan['schedule']) == 42
    result = runner.preflight_verify(confirm_plan, frozen, phase='confirm', candidate=CANDIDATE)
    assert result['ok'] is True and result['calls_planned'] == 42


def test_confirm_full_mock_transport(tmp_path, monkeypatch):
    """真实 screen 置备后走真实 confirm 入口；缺 variants/contract 会在此直接失败。"""
    ledger = lab._configure_ledger(tmp_path / 'ledger')
    lab._install_env(monkeypatch, lab._make_handler())
    out = lab._prepare(tmp_path)
    screen = runner.screen(str(out), str(ledger), execute=True, stdin=io.StringIO('CONTINUE\n'))
    assert screen['status'] == 'finished'
    assert screen['counts'].get('completed') == 56
    summary = runner.confirm(str(out), str(ledger), CANDIDATE, execute=True)
    assert summary['status'] == 'finished'
    assert summary['stop_reason'] == 'sequence_done'
    assert summary['candidate'] == CANDIDATE
    assert summary['counts'].get('completed') == 42
    state = json.loads((out / 'confirm.json').read_text())
    assert len(state['samples']) == 42
    assert all(row['variant'] in ('baseline', CANDIDATE) for row in state['samples'])


# ---------------------------------------------------------------- 契约漂移
@pytest.mark.parametrize('key,code', [
    ('prompt_sha256', 'contract_prompt_sha256'),
    ('prompt_version', 'contract_prompt_version'),
    ('wire_version', 'contract_wire_version'),
    ('protocol_version', 'contract_protocol_version'),
    ('report_schema_sha256', 'contract_report_schema_sha256'),
])
def test_contract_field_drift(tmp_path, key, code):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    plan['runtime_contract'][key] = 'drifted'
    _expect(plan, frozen, code, key)


def test_contract_schema_and_files(tmp_path):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)

    bad = copy.deepcopy(plan)
    bad['runtime_contract']['schema'] = 'flash-format-lab-runtime-contract:v0'
    _expect(bad, frozen, 'contract_schema_mismatch', 'runtime_contract.schema')

    bad = copy.deepcopy(plan)
    bad['runtime_contract'] = []
    _expect(bad, frozen, 'contract_schema_mismatch', 'runtime_contract')

    bad = copy.deepcopy(plan)
    bad['runtime_contract']['files']['protocol.py'] = '0' * 64
    _expect(bad, frozen, 'contract_file_drift', 'files.protocol.py')

    bad = copy.deepcopy(plan)
    bad['runtime_contract']['files'].pop('preflight.py')
    _expect(bad, frozen, 'contract_files_missing', 'files')


def test_contract_files_include_real_quick_input_digest(tmp_path):
    """输入投影主体是实验依赖：真实摘要、仅它漂移、旧集合缺项都必须被拒。"""
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    files = plan['runtime_contract']['files']
    assert set(files) == set(runner.contract_source_hashes())
    assert set(files) == {'runner.py', 'protocol.py', 'preflight.py', 'quick_input.py'}
    assert files['quick_input.py'] == runner.file_sha256(
        runner.ROOT / 'backend' / 'marketpilot' / 'quick_input.py')

    bad = copy.deepcopy(plan)
    bad['runtime_contract']['files']['quick_input.py'] = '0' * 64
    _expect(bad, frozen, 'contract_file_drift', 'files.quick_input.py')

    bad = copy.deepcopy(plan)
    bad['runtime_contract']['files'].pop('quick_input.py')
    _expect(bad, frozen, 'contract_files_missing', 'files')


def test_legacy_contract_only_for_readonly(tmp_path):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    del plan['runtime_contract']
    _expect(plan, frozen, 'legacy_contract_missing', 'runtime_contract')
    result = runner.preflight_verify(plan, frozen, phase='screen', allow_legacy=True)
    assert result['ok'] is True and result['legacy'] is True
    assert result['calls_planned'] == 56


def test_legacy_screen_plan_readonly_but_paid_rejected(tmp_path, monkeypatch):
    ledger = lab._configure_ledger(tmp_path / 'ledger')
    lab._insert_ledger_row(ledger, '2026-10-20', 'settled', '5.000000', '5.000000')
    lab._install_env(monkeypatch)
    out = lab._prepare(tmp_path)
    plan, _frozen = _load(out)
    plan.pop('runtime_contract')
    runner.write_json(out / 'plan.json', plan)
    before = _ledger_rows(ledger)

    preview = runner.screen(str(out), str(ledger), execute=False)
    assert preview['dry_run'] is True and preview['planned_calls'] == 56
    assert not (out / 'screen.json').exists()
    assert _ledger_rows(ledger) == before

    _forbid_provider(monkeypatch)
    with pytest.raises(runner.LabError) as caught:
        runner.screen(str(out), str(ledger), execute=True, stdin=io.StringIO('CONTINUE\n'))
    assert caught.value.code == 'legacy_contract_missing'
    assert not (out / 'screen.json').exists()
    assert not (out / 'balance-screen.json').exists()
    assert not (out / 'ledger-screen.json').exists()
    assert _ledger_rows(ledger) == before


def test_legacy_confirm_plan_paid_rejected(tmp_path, monkeypatch):
    ledger = lab._configure_ledger(tmp_path / 'ledger')
    _insert = lab._insert_ledger_row
    _insert(ledger, '2026-10-20', 'settled', '5.000000', '5.000000')
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    plan.pop('runtime_contract')
    runner.write_json(out / 'plan.json', plan)
    _screen_ready(out, plan, frozen)
    before = _ledger_rows(ledger)
    _forbid_provider(monkeypatch)
    with pytest.raises(runner.LabError) as caught:
        runner.confirm(str(out), str(ledger), CANDIDATE, execute=True)
    assert caught.value.code == 'legacy_contract_missing'
    assert not (out / 'confirm.json').exists()
    assert not (out / 'balance-confirm.json').exists()
    assert _ledger_rows(ledger) == before


# ---------------------------------------------------------------- 冻结输入
@pytest.mark.parametrize('case', [
    'frozen_hash', 'groups_duplicate', 'groups_order', 'group_event_count',
    'event_ids_invalid', 'group_hash', 'frozen_not_dict', 'group_name_type',
])
def test_frozen_rejections(tmp_path, case):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    groups = frozen['groups']
    if case == 'frozen_hash':
        groups[0]['events'][0]['excerpt'] += 'X'
        _expect(plan, frozen, 'frozen_hash_mismatch', 'frozen_sha256')
        return
    if case == 'frozen_not_dict':
        _expect(plan, [], 'frozen_mismatch', 'frozen-input')
        return
    if case == 'groups_duplicate':
        groups[1]['name'] = groups[0]['name']
        plan['groups'][1] = groups[0]['name']
        _rehash(plan, frozen)
        _expect(plan, frozen, 'groups_duplicate', 'frozen.groups')
        return
    if case == 'groups_order':
        plan['groups'] = list(reversed(plan['groups']))
        _expect(plan, frozen, 'groups_order', 'groups')
        return
    if case == 'group_event_count':
        groups[2]['events'] = []
        _rehash(plan, frozen)
        _expect(plan, frozen, 'group_event_count', 'frozen.groups[2].events')
        return
    if case == 'event_ids_invalid':
        events = groups[3]['events']
        events[1]['event_id'] = events[0]['event_id']
        _rehash(plan, frozen)
        _expect(plan, frozen, 'event_ids_invalid', 'frozen.groups[3].events')
        return
    if case == 'group_hash':
        plan['group_hashes'][groups[2]['name']] = '0' * 64
        _expect(plan, frozen, 'group_hash_mismatch', 'group_hashes[2]')
        return
    groups[1]['name'] = None
    plan['groups'][1] = None
    plan['frozen_sha256'] = runner.digest(frozen)
    _expect(plan, frozen, 'groups_count', 'frozen.groups[1].name')


def test_error_field_never_echoes_material(tmp_path):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    groups = frozen['groups']
    groups[4]['name'] = MARKER
    plan['groups'][4] = MARKER
    events = groups[4]['events']
    events[1]['event_id'] = events[0]['event_id']
    _rehash(plan, frozen)
    error = _expect(plan, frozen, 'event_ids_invalid', 'frozen.groups[4].events')
    assert MARKER not in error.field
    assert MARKER not in str(error)
    assert events[0]['event_id'] not in str(error)
    assert events[0]['excerpt'] not in str(error)


# ---------------------------------------------------------------- 槽位
def _slot_case(plan, case):
    schedule = plan['schedule']
    if case == 'missing':
        plan['schedule'] = schedule[:-1]
    elif case == 'extra':
        plan['schedule'] = schedule + [dict(schedule[-1], slot=schedule[-1]['slot'] + 1)]
    elif case == 'duplicate':
        schedule[5] = copy.deepcopy(schedule[4])
    elif case == 'reorder':
        schedule[0], schedule[1] = schedule[1], schedule[0]
    elif case == 'unknown_group':
        schedule[0]['group'] = 'nope'
    elif case == 'unknown_variant':
        schedule[0]['variant'] = 'nope'
    elif case == 'round':
        schedule[0]['round'] = 9
    elif case == 'variant':
        schedule[0]['variant'] = 'ids_only'
    elif case == 'probe_type':
        schedule[0]['probe'] = 'yes'
    elif case == 'slot_type':
        schedule[0]['slot'] = '1'
    elif case == 'slot_not_dict':
        schedule[0] = []
    elif case == 'slot_key':
        del schedule[0]['variant']
    else:  # pragma: no cover
        raise AssertionError('unknown case ' + case)


@pytest.mark.parametrize('case,code,field', [
    ('missing', 'schedule_slot_count', 'schedule'),
    ('extra', 'schedule_slot_count', 'schedule'),
    ('duplicate', 'schedule_duplicate', 'schedule'),
    ('reorder', 'schedule_order', 'schedule[0].slot'),
    ('unknown_group', 'schedule_unknown_group', 'schedule[0].group'),
    ('unknown_variant', 'schedule_unknown_variant', 'schedule[0].variant'),
    ('round', 'schedule_round_mismatch', 'schedule[0].round'),
    ('variant', 'schedule_variant_mismatch', 'schedule[0].variant'),
    ('probe_type', 'schedule_slot_invalid', 'schedule[0].probe'),
    ('slot_type', 'schedule_slot_invalid', 'schedule[0]'),
    ('slot_not_dict', 'schedule_slot_invalid', 'schedule[0]'),
    ('slot_key', 'schedule_slot_invalid', 'schedule[0].variant'),
])
def test_schedule_rejections(tmp_path, case, code, field):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    _slot_case(plan, case)
    _expect(plan, frozen, code, field)


# ---------------------------------------------------------------- 费用/模型参数
@pytest.mark.parametrize('key,value,code,field', [
    ('model', 'other-model', 'model_mismatch', 'model'),
    ('purpose', 'news_summary', 'purpose_mismatch', 'purpose'),
    ('max_tokens', True, 'max_tokens_mismatch', 'max_tokens'),
    ('temperature', True, 'temperature_invalid', 'temperature'),
    ('temperature', 1, 'temperature_invalid', 'temperature'),
    ('thinking', 'enabled', 'thinking_mismatch', 'thinking'),
    ('response_format', {}, 'response_format_mismatch', 'response_format'),
    ('cap_cny', '99.00', 'cap_mismatch', 'cap_cny'),
    ('production_changes', True, 'production_changes_mismatch', 'production_changes'),
    ('variants', ['baseline'], 'variants_mismatch', 'variants'),
    ('probe_gate_after', 3, 'probe_gate_mismatch', 'probe_gate_after'),
    ('calls_planned', 55, 'calls_planned_mismatch', 'calls_planned'),
    ('phase', 'confirm', 'phase_mismatch', 'phase'),
])
def test_limits_rejections(tmp_path, key, value, code, field):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    plan[key] = value
    _expect(plan, frozen, code, field)


def test_unknown_phase_rejected(tmp_path):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    _expect(plan, frozen, 'unknown_phase', 'phase', phase='probe')


# ---------------------------------------------------------------- confirm 参数
def test_confirm_parameter_rejections(tmp_path, monkeypatch):
    _out, plan, frozen, captured = _capture_confirm(tmp_path, monkeypatch)
    confirm_plan = captured['plan']
    assert confirm_plan is not None

    for bad_candidate in ('baseline', 'nope'):
        with pytest.raises(runner.LabError) as caught:
            runner.preflight_verify(confirm_plan, frozen, phase='confirm', candidate=bad_candidate)
        assert caught.value.code == 'candidate_invalid'
        assert caught.value.field == 'candidate'

    bad = copy.deepcopy(confirm_plan)
    bad['candidate'] = 'arrays_only'
    _expect(bad, frozen, 'candidate_mismatch', 'candidate', phase='confirm', candidate=CANDIDATE)

    bad = copy.deepcopy(confirm_plan)
    bad['schedule'] = bad['schedule'][:-1]
    _expect(bad, frozen, 'schedule_slot_count', 'schedule', phase='confirm', candidate=CANDIDATE)

    bad = copy.deepcopy(confirm_plan)
    bad['variants'] = ['baseline']
    _expect(bad, frozen, 'variants_mismatch', 'variants', phase='confirm', candidate=CANDIDATE)


# ---------------------------------------------------------------- 零调用
@pytest.mark.parametrize('case', ['disk_plan', 'memory_plan', 'memory_frozen'])
def test_execute_rejects_before_side_effects(tmp_path, monkeypatch, case):
    ledger = lab._configure_ledger(tmp_path / 'ledger')
    lab._insert_ledger_row(ledger, '2026-10-20', 'settled', '5.000000', '5.000000')
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    call_plan, call_frozen = plan, frozen
    if case == 'disk_plan':
        plan['runtime_contract']['prompt_version'] = 'drifted'
        runner.write_json(out / 'plan.json', plan)
        expected = 'contract_prompt_version'
    elif case == 'memory_plan':
        call_plan = copy.deepcopy(plan)
        call_plan['model'] = 'other-model'
        expected = 'model_mismatch'
    else:
        call_frozen = copy.deepcopy(frozen)
        call_frozen['groups'][0]['events'][0]['excerpt'] += 'X'
        expected = 'frozen_hash_mismatch'
    before_files = sorted(p.name for p in out.iterdir())
    before_rows = _ledger_rows(ledger)
    _forbid_provider(monkeypatch)
    with pytest.raises(runner.LabError) as caught:
        asyncio.run(runner.execute_phase(
            str(out), str(ledger), 'screen', execute=True,
            plan=None if case == 'disk_plan' else call_plan,
            frozen=None if case == 'disk_plan' else call_frozen,
            stdin=io.StringIO('CONTINUE\n'),
        ))
    assert caught.value.code == expected
    assert sorted(p.name for p in out.iterdir()) == before_files
    assert not (out / 'screen.json').exists()
    assert not (out / 'samples').exists()
    assert not list(out.glob('balance-*.json'))
    assert not list(out.glob('ledger-*.json'))
    assert _ledger_rows(ledger) == before_rows


# ---------------------------------------------------------------- 循环内漂移
def test_contract_drift_stops_after_one_request(tmp_path, monkeypatch):
    ledger = lab._configure_ledger(tmp_path / 'ledger')
    lab._insert_ledger_row(ledger, '2026-10-20', 'settled', '5.000000', '5.000000')
    requests = {'n': 0}
    handler = lab._make_handler()

    def counting(request):
        requests['n'] += 1
        return handler(request)

    lab._install_env(monkeypatch, counting)
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    live = runner.contract_source_hashes

    def drifting():
        hashes = live()
        if requests['n'] == 0:
            return hashes
        return {name: (value if name != 'runner.py' else 'f' * 64)
                for name, value in hashes.items()}

    monkeypatch.setattr(runner, 'contract_source_hashes', drifting)
    summary = asyncio.run(runner.execute_phase(
        str(out), str(ledger), 'screen', execute=True, plan=plan, frozen=frozen,
        stdin=io.StringIO('CONTINUE\n'),
    ))
    assert requests['n'] == 1
    assert summary['status'] == 'finished'
    assert summary['stop_reason'] == 'contract_drift'
    assert summary['counts'].get('completed') == 1
    assert summary['counts'].get('skipped') == 55

    state = json.loads((out / 'screen.json').read_text())
    assert state['contract_error'] == {'code': 'contract_file_drift', 'field': 'files.runner.py'}
    assert sum(1 for row in state['samples'] if row['status'] == 'completed') == 1
    assert all(row['status'] == 'skipped' for row in state['samples'] if row['slot'] > 1)

    rows = _ledger_rows(ledger)
    assert rows[0] == ('2026-10-20', 'settled', '5.000000', '5.000000')
    assert len(rows) == 2
    status = runner.LLMBudget(ledger).status()
    assert Decimal(status['daily_limit']) == Decimal('50')
    assert runner.committed(runner.LLMBudget(ledger)) > Decimal('5.000000')


# ---------------------------------------------------------------- CLI
def test_cli_preflight_ok_no_side_effects(tmp_path, monkeypatch, capsys):
    out = lab._prepare(tmp_path)
    before = sorted(p.name for p in out.iterdir())
    _forbid_provider(monkeypatch)
    code, payload, captured = _run_main(capsys, ['preflight', '--out', str(out)])
    assert code == 0
    assert payload['ok'] is True
    assert payload['phase'] == 'screen'
    assert payload['calls_planned'] == 56
    assert payload['semantic_verified'] is False
    assert 'Traceback' not in captured.err
    assert sorted(p.name for p in out.iterdir()) == before
    assert not (out / 'screen.json').exists()


def test_cli_preflight_confirm_plan(tmp_path, monkeypatch, capsys):
    out, plan, frozen, captured = _capture_confirm(tmp_path, monkeypatch)
    target = tmp_path / 'cli-confirm'
    target.mkdir()
    runner.write_json(target / 'plan.json', captured['plan'])
    runner.write_json(target / 'frozen-input.json', frozen)
    code, payload, _captured = _run_main(capsys, ['preflight', '--out', str(target)])
    assert code == 0
    assert payload['phase'] == 'confirm'
    assert payload['calls_planned'] == 42
    assert payload['groups'] == 7


@pytest.mark.parametrize('case,code', [
    ('missing_dir', 'plan_missing'),
    ('missing_frozen', 'frozen_missing'),
    ('bad_json', 'plan_invalid'),
    ('non_dict', 'plan_invalid'),
    ('bad_schema', 'plan_schema_mismatch'),
    ('unknown_phase', 'unknown_phase'),
    ('frozen_marker', 'frozen_hash_mismatch'),
])
def test_cli_preflight_rejections(tmp_path, monkeypatch, capsys, case, code):
    out = lab._prepare(tmp_path)
    plan, frozen = _load(out)
    target = tmp_path / 'cli'
    if case != 'missing_dir':
        target.mkdir()
    if case == 'missing_frozen':
        runner.write_json(target / 'plan.json', plan)
    elif case == 'bad_json':
        (target / 'plan.json').write_text('{not json')
        runner.write_json(target / 'frozen-input.json', frozen)
    elif case == 'non_dict':
        runner.write_json(target / 'plan.json', [])
        runner.write_json(target / 'frozen-input.json', frozen)
    elif case != 'missing_dir':
        if case == 'bad_schema':
            plan['schema'] = 'flash-format-lab-plan:v0'
        elif case == 'unknown_phase':
            plan['phase'] = 'probe'
        elif case == 'frozen_marker':
            frozen['groups'][0]['events'][0]['excerpt'] += MARKER
        runner.write_json(target / 'plan.json', plan)
        runner.write_json(target / 'frozen-input.json', frozen)
    _forbid_provider(monkeypatch)
    code_value, payload, captured = _run_main(capsys, ['preflight', '--out', str(target)])
    assert code_value == 1
    assert payload['stopped'] is True
    assert payload['no_automatic_retry'] is True
    assert payload['code'] == code
    assert payload['field']
    assert MARKER not in captured.out and MARKER not in captured.err
    assert 'Traceback' not in captured.err
    assert not list(target.glob('screen.json')) and not list(target.glob('confirm.json'))
    assert not list(target.glob('samples'))
    assert not list(target.glob('balance-*.json'))
    assert not list(target.glob('ledger-*.json'))
