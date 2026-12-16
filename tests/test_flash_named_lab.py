"""flash_named_lab 开发回归：不联网、不读真实账本/凭据、不调用旧 runner 全局补丁。

测试只使用临时目录、合成 7 组事件、假 LLM/余额/预算和假单样本执行器；
它验证控制器的槽位、拒绝顺序、终态、配对统计与合同逻辑，不代表真实模型
质量或收费结果。
"""

import asyncio
import hashlib
import json
import sqlite3
import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import flash_named_lab as lab  # noqa: E402

GROUPS = ('company_mix', 'market_mix', 'social_mix', 'opinion_control',
          'rumor_control', 'negation_control', 'injection_control')


def _event(group, index):
    text = '%s 合成事件 %d：公司披露收入增加，未提供发布前共识。' % (group, index)
    return {
        'event_id': hashlib.sha256(('%s:%d' % (group, index)).encode()).hexdigest()[:24],
        'title': text,
        'excerpt': text,
        'url': 'https://example.invalid/%s/%d' % (group, index),
        'published_at': '2026-10-01',
        'first_seen_at': None,
        'verification': '原始公告摘录',
        'source_primary': index == 0,
        'source_id': 'fixture-%s-%d' % (group, index),
        'source': 'news' if index == 0 else 'x',
        'time_precision': 'date',
        'user_material': index == 1,
        'matched_scope': 'company',
        'content_hash': hashlib.sha256(text.encode()).hexdigest(),
        'material_text_chars': len(text),
        'material_excerpt_chars': len(text),
        'synthetic': True,
    }


def fake_frozen():
    return {
        'schema': 'flash-format-lab-frozen:v1',
        'groups': [{
            'name': name,
            'symbol': 'TSTX',
            'origin': 'local',
            'instrument': {'ticker': 'TSTX', 'asset_type': 'company', 'related_symbols': ['TSTX']},
            'case_ids': ['C1', 'C2'],
            'manual_review': False,
            'manual_review_reason': None,
            'expected_scope': 'local',
            'events': [_event(name, 0), _event(name, 1)],
        } for name in GROUPS],
    }


def make_prepared(tmp_path):
    ledger = tmp_path / 'ledger'
    ledger.mkdir()
    (ledger / 'cache.sqlite3').write_bytes(b'')
    source = tmp_path / 'source-frozen.json'
    source.write_text(json.dumps(fake_frozen(), ensure_ascii=False))
    out = tmp_path / 'out'
    lab.prepare(source, out, ledger)
    return out, ledger


class ExplodingRuntime:
    def __getattr__(self, name):
        raise AssertionError('runtime touched before validation: ' + name)


class FakeBudget:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.db = self.directory / 'budget.sqlite3'
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE IF NOT EXISTS llm_budget_ledger '
                       '(id TEXT PRIMARY KEY, reserved TEXT, settled TEXT)')
            db.execute("INSERT OR REPLACE INTO llm_budget_ledger VALUES ('row','0.668712',NULL)")

    def status(self):
        return {'configured': True, 'paused': False, 'needs_review': False,
                'daily_limit': '50', 'remaining': '49.331288'}

    def estimate(self, model, payload, max_tokens=None, base=None):
        return Decimal('0.01')


class FakeLLM:
    async def close(self):
        return None


class FakeRuntime:
    def __init__(self, tmp_path):
        self.budget_obj = FakeBudget(tmp_path)

    def check_provider(self):
        return {'base': 'https://api.deepseek.com'}

    async def balance(self):
        return {'observed_at': lab.now(), 'epoch': time.time(), 'currency': 'CNY',
                'total_balance': '62.51', 'endpoint': 'fake'}

    def budget(self, ledger):
        return self.budget_obj

    def usage_store(self, ledger):
        return object()

    def llm(self, store, budget):
        return FakeLLM()


def phase_rows(out, phase, *, fail_at=None, cancel_at=None, calls=None):
    plan = json.loads((Path(out) / 'plan.json').read_text())

    async def sample(ctx):
        if calls is not None:
            calls.append(ctx.row['slot'])
        if cancel_at == ctx.row['slot']:
            raise asyncio.CancelledError()
        if fail_at == ctx.row['slot']:
            ctx.row['status'] = 'failed'
            ctx.row['error'] = 'fake_failure'
            return ctx.row
        ctx.row.update({
            'status': 'completed',
            'end_to_end_ms': 100,
            'output_tokens': 100,
            'message_bytes': {'system': 100, 'user': 900, 'total': 1000},
            'gates': {'protocol': True, 'coverage': True, 'social': True},
            'cache': {'hit': True, 'same_id': True, 'extra_calls': 0},
        })
        return ctx.row

    return sample, plan


# ---------------------------------------------------------------- prompts and schedule
def test_baseline_prompt_verbatim_and_candidate_only_appends():
    assert lab.prompt_for('baseline') == lab.QUICK_PROMPT
    candidate = lab.prompt_for('candidate')
    assert candidate.startswith(lab.QUICK_PROMPT + '\n')
    assert lab.SUFFIX in candidate
    assert candidate[len(lab.QUICK_PROMPT) + 1:] == lab.SUFFIX


def test_messages_keep_same_compact_and_event_ids():
    out = None
    groups = lab._freeze_groups(fake_frozen()['groups'])
    for variant in lab.VARIANTS:
        built = lab.build_messages(groups[0], variant)
        assert built['base_messages'][1] == built['prompt_messages'][1]
        assert [e['event_id'] for e in built['compact']['events']] == \
            [e['event_id'] for e in groups[0]['events']]
        assert built['prompt_messages'][0]['content'] == lab.prompt_for(variant)
    assert out is None


def test_schedules_are_fixed_unique_and_disjoint(tmp_path):
    out, _ = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    probe, screen, confirm = (plan['schedule'][phase] for phase in lab.PHASES)
    assert (len(probe), len(screen), len(confirm)) == (4, 24, 42)
    for rows in (probe, screen, confirm):
        keys = [(r['group'], r['round'], r['variant']) for r in rows]
        assert len(keys) == len(set(keys))
        assert [r['slot'] for r in rows] == list(range(1, len(rows) + 1))
    probe_keys = {(r['group'], r['round'], r['variant']) for r in probe}
    screen_keys = {(r['group'], r['round'], r['variant']) for r in screen}
    assert not probe_keys & screen_keys
    assert probe_keys == {(g, 1, v) for g in lab.PROBE_GROUPS for v in lab.VARIANTS}
    merged = probe + screen
    assert len(merged) == 28
    for group in GROUPS:
        for rnd in lab.SCREEN_ROUNDS:
            assert {(group, rnd, v) for v in lab.VARIANTS} <= {
                (r['group'], r['round'], r['variant']) for r in merged}
    for group in GROUPS:
        for rnd in lab.CONFIRM_ROUNDS:
            assert {(group, rnd, v) for v in lab.VARIANTS} <= {
                (r['group'], r['round'], r['variant']) for r in confirm}


# ---------------------------------------------------------------- rejection before provider
def test_bad_contract_and_schedule_rejected_before_provider(tmp_path):
    out, ledger = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    frozen = json.loads((out / 'frozen-input.json').read_text())

    broken = json.loads(json.dumps(plan))
    broken['runtime_contract']['protocol_version'] = 'other'
    with pytest.raises(lab.NamedLabError) as error:
        lab.verify_plan(broken, frozen, 'probe')
    assert error.value.code == 'contract_protocol_version'

    broken = json.loads(json.dumps(plan))
    broken['schedule']['probe'][0]['slot'] = 99
    with pytest.raises(lab.NamedLabError):
        lab.verify_plan(broken, frozen, 'probe')

    with pytest.raises(lab.NamedLabError) as error:
        lab.verify_plan(plan, frozen, 'probe', ledger=tmp_path)
    assert error.value.code == 'ledger_mismatch'

    drifted = json.loads(json.dumps(plan))
    drifted['runtime_contract']['protocol_version'] = 'drifted'
    (out / 'plan.json').write_text(json.dumps(drifted))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'probe', runtime=ExplodingRuntime()))
    assert error.value.code == 'contract_protocol_version'


def test_bad_paths_and_absolute_requirement(tmp_path):
    ledger = tmp_path / 'ledger'
    ledger.mkdir()
    with pytest.raises(lab.NamedLabError) as error:
        lab.prepare(tmp_path / 'x.json', 'relative-out', ledger)
    assert error.value.code == 'out_not_absolute'
    (ledger / 'cache.sqlite3').write_bytes(b'')
    with pytest.raises(lab.NamedLabError) as error:
        lab.prepare(tmp_path / 'missing.json', tmp_path / 'out', ledger)
    assert error.value.code == 'frozen_missing'
    ledger2 = tmp_path / 'ledger2'
    ledger2.mkdir()
    source = tmp_path / 'valid-frozen.json'
    source.write_text(json.dumps(fake_frozen(), ensure_ascii=False))
    with pytest.raises(lab.NamedLabError) as error:
        lab.prepare(source, tmp_path / 'out2', ledger2)
    assert error.value.code == 'ledger_sqlite_missing'
    with pytest.raises(lab.NamedLabError) as error:
        lab.prepare(source, ROOT / 'data' / 'named-lab', ledger)
    assert error.value.code == 'production_data_path'


def test_prepare_refuses_overwrite(tmp_path):
    out, ledger = make_prepared(tmp_path)
    with pytest.raises(lab.NamedLabError) as error:
        lab.prepare(tmp_path / 'source-frozen.json', out, ledger)
    assert error.value.code == 'prepare_refuses_overwrite'


def test_review_gate_missing_wrong_hash_and_not_approved(tmp_path):
    out, ledger = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    (out / 'probe.json').write_text(json.dumps({'schema': lab.PHASE_SCHEMA,
                                                'phase': 'probe', 'status': 'finished'}))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'screen', execute=True,
                                  runtime=ExplodingRuntime()))
    assert error.value.code == 'review_missing'
    (out / 'probe-review.json').write_text(json.dumps({'approved': True, 'plan_hash': 'bad'}))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'screen', execute=True,
                                  runtime=ExplodingRuntime()))
    assert error.value.code == 'review_plan_mismatch'
    (out / 'probe-review.json').write_text(json.dumps({'approved': False,
                                                       'plan_hash': lab.plan_sha256(plan)}))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'screen', execute=True,
                                  runtime=ExplodingRuntime()))
    assert error.value.code == 'review_not_approved'


def test_existing_phase_never_replayed(tmp_path):
    out, ledger = make_prepared(tmp_path)
    (out / 'probe.json').write_text(json.dumps({'schema': lab.PHASE_SCHEMA,
                                                'phase': 'probe', 'status': 'running'}))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'probe', execute=True,
                                  runtime=ExplodingRuntime()))
    assert error.value.code == 'phase_already_exists'


# ---------------------------------------------------------------- budget gate
def test_budget_gate_keeps_cap_and_review_policy():
    state = {'configured': True, 'paused': False, 'needs_review': False,
             'daily_limit': '50', 'remaining': '49.3'}
    assert lab.budget_gate(state, Decimal('0.668712'), Decimal('0.01')) is True
    with pytest.raises(lab.NamedLabError) as error:
        lab.budget_gate(dict(state, needs_review=True), Decimal('0.668712'), Decimal('0.01'))
    assert error.value.code == 'ledger_needs_review'
    with pytest.raises(lab.NamedLabError) as error:
        lab.budget_gate(dict(state, daily_limit='49'), Decimal('0.668712'), Decimal('0.01'))
    assert error.value.code == 'ledger_cap_mismatch'
    with pytest.raises(lab.NamedLabError) as error:
        lab.budget_gate(state, Decimal('49.99'), Decimal('0.02'))
    assert error.value.code == 'cap_exceeded'


# ---------------------------------------------------------------- execution and terminal states
def test_probe_one_call_per_slot_and_completion(tmp_path):
    out, ledger = make_prepared(tmp_path)
    calls = []
    sample, _ = phase_rows(out, 'probe', calls=calls)
    summary = asyncio.run(lab.run_phase(out, ledger, 'probe', execute=True,
                                        runtime=FakeRuntime(tmp_path), sample_runner=sample))
    assert summary['status'] == 'finished'
    assert summary['stop_reason'] == 'sequence_done'
    assert calls == [1, 2, 3, 4]
    state = json.loads((out / 'probe.json').read_text())
    assert state['status'] == 'finished'
    assert all(row['status'] == 'completed' for row in state['samples'])
    assert (out / 'balance-probe.json').is_file()


def test_failure_stops_remaining_calls(tmp_path):
    out, ledger = make_prepared(tmp_path)
    calls = []
    sample, _ = phase_rows(out, 'probe', fail_at=2, calls=calls)
    summary = asyncio.run(lab.run_phase(out, ledger, 'probe', execute=True,
                                        runtime=FakeRuntime(tmp_path), sample_runner=sample))
    assert summary['status'] == 'finished'
    assert summary['stop_reason'] == 'sequence_stopped'
    assert calls == [1, 2]
    state = json.loads((out / 'probe.json').read_text())
    statuses = [row['status'] for row in state['samples']]
    assert statuses == ['completed', 'failed', 'skipped', 'skipped']


def test_cancellation_leaves_terminal_phase(tmp_path):
    out, ledger = make_prepared(tmp_path)
    calls = []
    sample, _ = phase_rows(out, 'probe', cancel_at=2, calls=calls)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(lab.run_phase(out, ledger, 'probe', execute=True,
                                  runtime=FakeRuntime(tmp_path), sample_runner=sample))
    state = json.loads((out / 'probe.json').read_text())
    assert state['status'] == 'finished'
    assert state['stop_reason'] == 'phase_interrupted'
    statuses = [row['status'] for row in state['samples']]
    assert statuses == ['completed', 'interrupted', 'skipped', 'skipped']


# ---------------------------------------------------------------- analysis
def _row(group, rnd, variant, *, status='completed', gates=True, cache=True,
         ms=100, tokens=1000, body=900, header=100):
    return {
        'group': group, 'round': rnd, 'variant': variant, 'status': status,
        'gates': {key: bool(gates) for key in lab.GATE_KEYS},
        'cache': {'hit': bool(cache), 'same_id': bool(cache), 'extra_calls': 0},
        'end_to_end_ms': ms, 'output_tokens': tokens,
        'timings': {'response_body_ms': ms * 0.7, 'response_headers_ms': ms * 0.3},
        'message_bytes': {'system': header, 'user': body, 'total': body + header},
    }


def test_pair_stats_uses_round_ratios_and_flags_missing_pairs():
    rows = []
    for group in GROUPS:
        for rnd in lab.SCREEN_ROUNDS:
            rows.append(_row(group, rnd, 'baseline', ms=100, tokens=1000, body=1000, header=1000))
            rows.append(_row(group, rnd, 'candidate', ms=80, tokens=900, body=800, header=1200))
    stats = lab.pair_stats(rows, GROUPS, lab.SCREEN_ROUNDS)
    assert stats['samples'] == 28
    assert stats['pairs'] == 14
    assert stats['eligible'] is True
    assert abs(stats['overall']['ms_ratio'] - 0.8) < 1e-9
    assert abs(stats['overall']['output_tokens_ratio'] - 0.9) < 1e-9
    assert abs(stats['overall']['input_user_bytes_ratio'] - 0.8) < 1e-9
    assert abs(stats['overall']['input_system_bytes_ratio'] - 1.2) < 1e-9
    assert abs(stats['overall']['response_body_ms_ratio'] - 0.8) < 1e-9
    assert abs(stats['overall']['response_headers_ms_ratio'] - 0.8) < 1e-9

    missing = [row for row in rows
               if not (row['group'] == 'market_mix' and row['round'] == 1
                       and row['variant'] == 'candidate')]
    stats = lab.pair_stats(missing, GROUPS, lab.SCREEN_ROUNDS)
    assert stats['eligible'] is False
    assert 'pair_missing' in stats['issues']

    duplicate = rows + [dict(rows[0])]
    stats = lab.pair_stats(duplicate, GROUPS, lab.SCREEN_ROUNDS)
    assert stats['eligible'] is False
    assert 'sample_duplicate' in stats['issues']


def _phase_state(phase, schedule, *, plan=None, **metrics):
    samples = []
    for slot in schedule:
        qualifier = dict(slot)
        if slot['variant'] == 'candidate':
            qualifier.update({'ms': 80, 'tokens': 900, 'body': 800, 'header': 1200})
        else:
            qualifier.update({'ms': 100, 'tokens': 1000, 'body': 1000, 'header': 1000})
        samples.append(_row(slot['group'], slot['round'], slot['variant'], **{
            'ms': qualifier['ms'], 'tokens': qualifier['tokens'],
            'body': qualifier['body'], 'header': qualifier['header'], **metrics}))
    return {'schema': lab.PHASE_SCHEMA, 'phase': phase, 'status': 'finished',
            'fingerprint': {'plan_sha256': lab.plan_sha256(plan)},
            'samples': samples}


def test_analyze_requires_manual_review_and_counts_pairs(tmp_path):
    out, _ = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    for phase in lab.PHASES:
        state = _phase_state(phase, plan['schedule'][phase], plan=plan)
        (out / lab.PHASE_FILES[phase]).write_text(json.dumps(state))

    report = lab.analyze(out)
    assert report['screen']['samples'] == 28
    assert report['screen']['pairs'] == 14
    assert report['confirm']['samples'] == 42
    assert report['confirm']['pairs'] == 21
    assert report['confirm']['eligible'] is True
    assert report['manual_review']['approved'] is False
    assert report['verdict']['eligible'] is False
    assert 'manual_review_missing' in report['verdict']['reasons']
    assert report['verdict']['production_eligible'] is False

    review = tmp_path / 'manual.json'
    review.write_text(json.dumps({
        'schema': lab.MANUAL_REVIEW_SCHEMA,
        'approved': True,
        'plan_hash': lab.plan_sha256(plan),
        'groups': list(GROUPS),
    }))
    report = lab.analyze(out, review)
    assert report['manual_review']['all_groups'] is True
    assert report['verdict']['eligible'] is True
    assert report['verdict']['improvement_10_percent'] is True
    assert report['verdict']['production_eligible'] is True

    partial = tmp_path / 'partial.json'
    partial.write_text(json.dumps({
        'schema': lab.MANUAL_REVIEW_SCHEMA,
        'approved': True,
        'plan_hash': lab.plan_sha256(plan),
        'groups': list(GROUPS[:-1]),
    }))
    report = lab.analyze(out, partial)
    assert report['verdict']['eligible'] is False
    assert report['verdict']['production_eligible'] is False

@pytest.mark.parametrize('mutation,code', [
    ('failed', 'previous_phase_ineligible'),
    ('missing', 'previous_phase_ineligible'),
    ('cache', 'previous_phase_ineligible'),
    ('other_plan', 'previous_phase_mismatch'),
])
def test_approved_review_cannot_bypass_failed_or_foreign_previous_phase(tmp_path, mutation, code):
    out, ledger = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    state = lab._new_phase('probe', plan)
    for row in state['samples']:
        row.update(_row(row['group'], row['round'], row['variant']))
        row['usage_count'] = 1
    state.update(status='finished', stop_reason='sequence_done')
    # A legitimate predecessor remains accepted before exercising the mutation.
    (out / 'probe.json').write_text(json.dumps(state))
    lab._require_previous_phase(out, 'screen', plan)
    if mutation == 'failed':
        state['samples'][0]['status'] = 'failed'
    elif mutation == 'missing':
        state['samples'].pop()
    elif mutation == 'cache':
        state['samples'][0]['cache']['same_id'] = False
    else:
        state['fingerprint']['plan_sha256'] = 'foreign'
    (out / 'probe.json').write_text(json.dumps(state))
    (out / 'probe-review.json').write_text(json.dumps({
        'approved': True, 'plan_hash': lab.plan_sha256(plan),
    }))
    with pytest.raises(lab.NamedLabError) as error:
        asyncio.run(lab.run_phase(out, ledger, 'screen', execute=True,
                                  runtime=ExplodingRuntime()))
    assert error.value.code == code


def test_http_wait_metrics_do_not_use_request_message_bytes():
    baseline = _row('company_mix', 1, 'baseline', ms=100, body=1000, header=1000)
    candidate = _row('company_mix', 1, 'candidate', ms=80, body=800, header=1200)
    candidate['timings'] = {'response_body_ms': 42, 'response_headers_ms': 24}
    stats = lab.pair_stats([baseline, candidate], ['company_mix'], (1,))
    assert stats['eligible'] is True
    assert stats['overall']['response_body_ms_ratio'] == 0.6
    assert stats['overall']['response_headers_ms_ratio'] == 0.8
    assert stats['overall']['input_user_bytes_ratio'] == 0.8
    assert stats['overall']['input_system_bytes_ratio'] == 1.2


def test_analyze_rejects_foreign_phase_even_with_matching_manual_review(tmp_path):
    out, _ = make_prepared(tmp_path)
    plan = json.loads((out / 'plan.json').read_text())
    for phase in lab.PHASES:
        state = _phase_state(phase, plan['schedule'][phase], plan=plan)
        if phase == 'confirm':
            state['fingerprint']['plan_sha256'] = 'foreign'
        (out / lab.PHASE_FILES[phase]).write_text(json.dumps(state))
    review = tmp_path / 'manual.json'
    review.write_text(json.dumps({'schema': lab.MANUAL_REVIEW_SCHEMA,
        'approved': True, 'plan_hash': lab.plan_sha256(plan), 'groups': list(GROUPS)}))
    report = lab.analyze(out, review)
    assert report['verdict']['production_eligible'] is False
    assert 'confirm_plan_mismatch' in report['verdict']['reasons']
