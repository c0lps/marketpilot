"""具名 JSON 去冗余实验的薄控制器（默认离线，probe/screen/confirm 分开运行）。

本文件只做四件事：冻结 7 组输入并生成本阶段计划；按固定槽位调用**原**实验
runner 的 provider/LLM/Facade/NI/Store/budget/usage 设施；用原机械门槛判定
样本；读取持久记录做配对统计。它不复制 HTTP 客户端或费用算法，不改生产
QUICK_PROMPT/QuickReport/业务校验/预算，不写生产 data，也不创建账本或日预算。

只有 ``run ... --execute`` 才可能产生真实模型调用；``prepare``/``run`` 默认
dry-run/``analyze`` 都不联网。任何异常、取消或合同漂移都会把当前阶段落成
终态并保存已开始样本，不会自动重试或"接着跑"。
"""

import argparse
import asyncio
import copy
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from statistics import median
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAB_DIR = HERE / 'flash_format_lab'
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(LAB_DIR))

import preflight  # noqa: E402
import protocol as legacy_protocol  # noqa: E402
import runner  # noqa: E402
from marketpilot.adapters.llm import LLM  # noqa: E402
from marketpilot.llm_budget import LLMBudget  # noqa: E402
from marketpilot.news_intelligence import (  # noqa: E402
    QUICK_PROMPT,
    QUICK_PROMPT_VERSION,
    NewsIntelligence,
)
from marketpilot.quick_input import build_quick_input  # noqa: E402
from marketpilot.storage import Store  # noqa: E402

SCHEMA = 'flash-named-lab-plan:v1'
FROZEN_SCHEMA = 'flash-named-lab-frozen:v1'
PHASE_SCHEMA = 'flash-named-lab-phase:v1'
ANALYSIS_SCHEMA = 'flash-named-lab-analysis:v1'
MANUAL_REVIEW_SCHEMA = 'flash-named-manual-review:v1'
EXPERIMENT = 'sufficient-named:v1'
PROTOCOL_VERSION = 'flash-named-dedup:v1'
CANDIDATE = 'candidate'
VARIANTS = ('baseline', 'candidate')
PHASES = ('probe', 'screen', 'confirm')
PROBE_GROUPS = ('company_mix', 'opinion_control')
PHASE_CALLS = {'probe': 4, 'screen': 24, 'confirm': 42}
SCREEN_MERGED_SAMPLES = 28
CONFIRM_SAMPLES = 42
SCREEN_ROUNDS = (1, 2)
CONFIRM_ROUNDS = (1, 2, 3)
CAP = runner.CAP
MODEL = runner.MODEL
PURPOSE = runner.PURPOSE
MAX_TOKENS = runner.MAX_TOKENS
OUTPUT_CEILING = runner.OUTPUT_CEILING
BALANCE_MAX_AGE_SECONDS = runner.BALANCE_MAX_AGE_SECONDS
IMPROVEMENT_THRESHOLD = 0.90
REGRESSION_THRESHOLD = 1.10
GATE_KEYS = ('protocol', 'coverage', 'social')

SUFFIX = (
    '输出去重：每个输入事件都必须保留一项具名stock_impacts，原event_id完整照抄；'
    '枚举和证据边界完全按前文。summary、reason、facts、scenarios、limitations不要重复转述同一判断。'
    'facts/scenarios都允许[]：只在能补充材料支持的具体信息时填写；'
    '不为填槽输出‘若后续有公告再看’等通用情景或重复摘要。'
    '不能删除材料支持的重要数字、主体、否定、限定或待核验条件，必要时仍写入对应结构。'
    'limitations只写本组材料特有、尚未在其它字段表达的缺口；'
    '本机后处理已固定追加覆盖/输入选取范围说明，以及‘标题/摘要初筛、未独立核实、'
    '未接全文/发布前共识、非幅度概率预测、不自动深研交易’说明，不必再次生成这些通用句。'
    '与材料有关的主体身份不明、反证、上下文缺失、截断/否定风险仍要清楚表达。'
)
CANDIDATE_PROMPT = QUICK_PROMPT + '\n' + SUFFIX

CONTRACT_FILES = {
    'flash_named_lab.py': Path(__file__).resolve(),
    'news_intelligence.py': ROOT / 'backend' / 'marketpilot' / 'news_intelligence.py',
    'llm.py': ROOT / 'backend' / 'marketpilot' / 'adapters' / 'llm.py',
    'llm_budget.py': ROOT / 'backend' / 'marketpilot' / 'llm_budget.py',
}
REVIEW_FILES = {'screen': 'probe-review.json', 'confirm': 'screen-review.json'}
PHASE_FILES = {'probe': 'probe.json', 'screen': 'screen.json', 'confirm': 'confirm.json'}


class NamedLabError(RuntimeError):
    """固定、无值的实验控制错误；``code``/``field`` 供调用方稳定匹配。"""

    def __init__(self, code, field=''):
        self.code = code
        self.field = field
        RuntimeError.__init__(self, code + (':' + field if field else ''))


def _fail(code, field=''):
    raise NamedLabError(code, field)


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    try:
        return runner.read_json(path)
    except (OSError, ValueError):
        _fail('json_unreadable', str(path))


def write_json(path, value):
    runner.write_json(path, value)


def prompt_for(variant):
    if variant == 'baseline':
        return QUICK_PROMPT
    if variant == 'candidate':
        return CANDIDATE_PROMPT
    _fail('unknown_variant', 'variant')


def prompt_sha256(variant):
    return hashlib.sha256(prompt_for(variant).encode()).hexdigest()


# ---------------------------------------------------------------- runtime contract
def source_contract():
    """旧 runner 契约 + 本实验执行文件摘要 + 组合提示标识。"""
    contract = dict(runner.runtime_contract())
    contract['protocol_version'] = PROTOCOL_VERSION
    contract['files'] = dict(contract['files']) | {
        name: file_sha256(path) for name, path in CONTRACT_FILES.items()}
    contract['experiment'] = {
        'name': EXPERIMENT,
        'protocol_version': PROTOCOL_VERSION,
        'baseline_prompt_sha256': prompt_sha256('baseline'),
        'candidate_prompt_sha256': prompt_sha256('candidate'),
        'suffix_sha256': hashlib.sha256(SUFFIX.encode()).hexdigest(),
        'candidate_is_baseline_plus_suffix': True,
    }
    return contract


def runtime_limits():
    return {
        'variants': list(VARIANTS),
        'model': MODEL,
        'purpose': PURPOSE,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': 'disabled',
        'response_format': {'type': 'json_object'},
        'cap_cny': str(CAP),
        'production_changes': False,
        'experiment': EXPERIMENT,
        'protocol_version': PROTOCOL_VERSION,
        'phases': dict(PHASE_CALLS),
    }


def _preflight(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except preflight.PreflightError as error:
        raise NamedLabError(error.code, error.field) from None


def check_contract(declared, live=None):
    _preflight(preflight.check_contract,
               {'runtime_contract': declared}, live or source_contract(), allow_legacy=False)
    experiment = (declared or {}).get('experiment')
    if not isinstance(experiment, dict) or experiment != (live or source_contract()).get('experiment'):
        _fail('contract_experiment_mismatch', 'runtime_contract.experiment')
    return True


# ---------------------------------------------------------------- schedules
def _variant_order(round_no, offset):
    order = list(VARIANTS)
    if (round_no + offset) % 2:
        order.reverse()
    return order


def _canonical_screen(groups):
    slots = []
    for rnd in SCREEN_ROUNDS:
        for offset in range(len(groups)):
            group = groups[(offset + rnd - 1) % len(groups)]
            for variant in _variant_order(rnd, offset):
                slots.append({'round': rnd, 'group': group['name'], 'variant': variant, 'probe': False})
    return slots


def _number_slots(slots):
    numbered = []
    for index, slot in enumerate(slots, 1):
        numbered.append({
            'slot': index,
            'round': slot['round'],
            'group': slot['group'],
            'variant': slot['variant'],
            'probe': bool(slot['probe']),
        })
    return numbered


def _is_probe_slot(slot):
    return slot['round'] == 1 and slot['group'] in PROBE_GROUPS


def build_phase_schedule(groups, phase):
    """按组/轮交替 B/C 次序的固定槽位；probe 是 28 槽中的前 4 个可执行子集。"""
    if phase == 'probe':
        slots = [slot for slot in _canonical_screen(groups) if _is_probe_slot(slot)]
    elif phase == 'screen':
        slots = [slot for slot in _canonical_screen(groups) if not _is_probe_slot(slot)]
    elif phase == 'confirm':
        slots = []
        for rnd in CONFIRM_ROUNDS:
            for offset in range(len(groups)):
                group = groups[offset]
                for variant in _variant_order(rnd, offset):
                    slots.append({'round': rnd, 'group': group['name'],
                                  'variant': variant, 'probe': False})
    else:
        _fail('unknown_phase', 'phase')
    return _number_slots(slots)


def merged_screen_pairs(screen_rows, probe_rows):
    """screen 统计口径：probe 4 + screen 24，共用同一 (group, round, variant) 键。"""
    return list(probe_rows) + list(screen_rows)


# ---------------------------------------------------------------- paths
def resolve_absolute(path, label):
    raw = Path(path)
    if not raw.is_absolute():
        _fail(label + '_not_absolute', label)
    return raw.resolve()


def guard_paths(out, ledger):
    out = resolve_absolute(out, 'out')
    ledger = resolve_absolute(ledger, 'ledger')
    try:
        runner.guard_write_path(out, 'out')
        runner.guard_write_path(ledger, 'ledger')
    except runner.LabError:
        _fail('production_data_path', 'out/ledger')
    if out == ledger or out in ledger.parents or ledger in out.parents:
        _fail('out_ledger_overlap', 'out/ledger')
    if not ledger.is_dir():
        _fail('ledger_missing', 'ledger')
    if not (ledger / 'cache.sqlite3').is_file():
        _fail('ledger_sqlite_missing', 'ledger')
    return out, ledger


# ---------------------------------------------------------------- plan verification
def verify_plan(plan, frozen, phase, *, out=None, ledger=None, contract=None):
    """本地重算合同/冻结/槽位/上限；任何坏值都在 provider/预算/模型之前拒绝。"""
    if phase not in PHASES:
        _fail('unknown_phase', 'phase')
    if not isinstance(plan, dict) or plan.get('schema') != SCHEMA:
        _fail('plan_schema_mismatch', 'schema')
    if plan.get('experiment') != EXPERIMENT or plan.get('protocol_version') != PROTOCOL_VERSION:
        _fail('plan_experiment_mismatch', 'experiment')
    check_contract(plan.get('runtime_contract'), contract)
    if plan.get('variants') != list(VARIANTS) or plan.get('candidate') != CANDIDATE:
        _fail('variants_mismatch', 'variants')
    if plan.get('runtime_limits') != runtime_limits():
        _fail('limits_mismatch', 'runtime_limits')
    _preflight(preflight.check_limits, plan, runtime_limits())
    groups = _preflight(preflight.check_frozen,
                        {'frozen_sha256': plan.get('frozen_sha256'),
                         'group_hashes': plan.get('group_hashes'),
                         'groups': plan.get('groups')},
                        frozen, validate_refs=legacy_protocol.validate_refs)
    if phase not in plan.get('phases', {}) or plan['phases'].get(phase) != PHASE_CALLS[phase]:
        _fail('phase_count_mismatch', 'phases')
    expected = build_phase_schedule(groups, phase)
    if len(expected) != PHASE_CALLS[phase]:
        _fail('schedule_count_mismatch', 'schedule')
    declared = plan.get('schedule')
    if not isinstance(declared, dict) or phase not in declared:
        _fail('schedule_missing', 'schedule')
    _preflight(preflight.check_schedule,
               {'schedule': declared[phase], 'variants': list(VARIANTS)},
               groups, expected, list(VARIANTS))
    if plan.get('calls_planned', {}).get(phase) != len(expected):
        _fail('calls_planned_mismatch', 'calls_planned')
    if out is not None and str(resolve_absolute(out, 'out')) != plan.get('out'):
        _fail('out_mismatch', 'out')
    if ledger is not None and str(resolve_absolute(ledger, 'ledger')) != plan.get('ledger'):
        _fail('ledger_mismatch', 'ledger')
    return groups


# ---------------------------------------------------------------- prepare
def _validate_frozen_groups(frozen):
    groups = frozen.get('groups') if isinstance(frozen, dict) else None
    if not isinstance(groups, list) or len(groups) != 7:
        _fail('groups_count', 'frozen.groups')
    hashes = {}
    names = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or not isinstance(group.get('name'), str):
            _fail('groups_count', 'frozen.groups[%d]' % index)
        names.append(group['name'])
        events = group.get('events')
        hashes[group['name']] = digest(events) if isinstance(events, list) else None
    stub = {'frozen_sha256': digest(frozen), 'group_hashes': hashes, 'groups': names}
    return _preflight(preflight.check_frozen, stub, frozen,
                      validate_refs=legacy_protocol.validate_refs)


def _freeze_groups(groups):
    frozen_groups = []
    for group in groups:
        compact, selection = build_quick_input(group['symbol'], group['instrument'], group['events'])
        event_ids = [e['event_id'] for e in group['events']]
        compact_ids = [e.get('event_id') for e in compact.get('events', [])]
        if compact_ids != event_ids:
            _fail('compact_event_order_mismatch', 'frozen.groups')
        legacy_protocol.validate_refs(compact_ids)
        frozen_groups.append({
            'name': group['name'],
            'symbol': group['symbol'],
            'origin': group.get('origin'),
            'instrument': copy.deepcopy(group['instrument']),
            'case_ids': list(group.get('case_ids') or []),
            'manual_review': bool(group.get('manual_review')),
            'manual_review_reason': group.get('manual_review_reason'),
            'expected_scope': group.get('expected_scope'),
            'events': copy.deepcopy(group['events']),
            'compact': compact,
            'compact_sha256': digest(compact),
            'selection_sha256': digest(selection),
        })
    return frozen_groups


def prepare(frozen_path, out, ledger):
    """冻结 7 组原始事件并重建 compact；只写 out，不建账本/不碰生产。"""
    out, ledger = guard_paths(out, ledger)
    source = resolve_absolute(frozen_path, 'frozen')
    if not source.is_file():
        _fail('frozen_missing', 'frozen')
    for name in ('plan.json', 'frozen-input.json') + tuple(PHASE_FILES.values()):
        if (out / name).exists():
            _fail('prepare_refuses_overwrite', name)
    if (out / 'samples').exists():
        _fail('prepare_refuses_overwrite', 'samples')
    source_frozen = read_json(source)
    groups = _validate_frozen_groups(source_frozen)
    frozen_groups = _freeze_groups(groups)
    frozen = {
        'schema': FROZEN_SCHEMA,
        'created_at': now(),
        'source': {'origin': str(source), 'sha256': file_sha256(source)},
        'scope': '冻结事件入口仅用于具名输出去冗余实验；不代表采集、匹配或独立核验覆盖',
        'experiment': EXPERIMENT,
        'protocol_version': PROTOCOL_VERSION,
        'prompt_version': QUICK_PROMPT_VERSION,
        'groups': frozen_groups,
    }
    plan = {
        'schema': SCHEMA,
        'created_at': now(),
        'experiment': EXPERIMENT,
        'protocol_version': PROTOCOL_VERSION,
        'variants': list(VARIANTS),
        'candidate': CANDIDATE,
        'groups': [g['name'] for g in frozen_groups],
        'phases': dict(PHASE_CALLS),
        'calls_planned': {phase: PHASE_CALLS[phase] for phase in PHASES},
        'schedule': {phase: build_phase_schedule(frozen_groups, phase) for phase in PHASES},
        'cap_cny': str(CAP),
        'model': MODEL,
        'purpose': PURPOSE,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': 'disabled',
        'response_format': {'type': 'json_object'},
        'production_changes': False,
        'frozen_sha256': digest(frozen),
        'group_hashes': {g['name']: digest(g['events']) for g in frozen_groups},
        'runtime_contract': source_contract(),
        'runtime_limits': runtime_limits(),
        'out': str(out),
        'ledger': str(ledger),
        'ledger_policy': {
            'cap_cny': str(CAP),
            'existing_ledger_only': True,
            'reset': False,
            'needs_review': 'never cleared by this controller',
        },
        'review_policy': {
            'screen': 'probe-review.json {approved:true, plan_hash:<plan digest>}',
            'confirm': 'screen-review.json {approved:true, plan_hash:<plan digest>}',
        },
    }
    for phase in PHASES:
        verify_plan(plan, frozen, phase)
    write_json(out / 'frozen-input.json', frozen)
    write_json(out / 'plan.json', plan)
    return {
        'prepared': str(out),
        'ledger': str(ledger),
        'groups': len(frozen_groups),
        'calls_planned': dict(PHASE_CALLS),
        'samples_planned': {phase: PHASE_CALLS[phase] for phase in PHASES},
        'plan_sha256': digest(plan),
        'executed': False,
    }


# ---------------------------------------------------------------- budget gate
def budget_gate(state, prior, estimate):
    """收费前最后一道本地闸门；与旧 runner 同义，不修改账本。"""
    if not isinstance(state, dict) or state.get('needs_review') is True:
        _fail('ledger_needs_review', 'needs_review')
    if state.get('configured') is not True:
        _fail('ledger_not_configured', 'configured')
    try:
        daily = Decimal(str(state.get('daily_limit')))
    except (ArithmeticError, ValueError, TypeError):
        _fail('ledger_limit_invalid', 'daily_limit')
    if daily != CAP:
        _fail('ledger_cap_mismatch', 'daily_limit')
    if prior + estimate > CAP:
        _fail('cap_exceeded', 'cap_cny')
    return True


def cache_ok(cache):
    return (isinstance(cache, dict) and cache.get('hit') is True
            and cache.get('same_id') is True and cache.get('extra_calls') == 0)


# ---------------------------------------------------------------- runtime services
class Runtime:
    """真实设施入口；测试注入替身只用于本控制器，不 monkeypatch 旧 runner。"""

    def check_provider(self):
        return runner.check_provider()

    async def balance(self):
        return await runner.balance()

    def budget(self, ledger):
        return LLMBudget(ledger)

    def usage_store(self, ledger):
        return Store(ledger)

    def sample_store(self, path):
        return Store(path)

    def llm(self, store, budget):
        return LLM(store, budget)

    def ni(self, service):
        return NewsIntelligence(service)

    def facade(self, llm, base_messages, prompt_messages, refs, record):
        # variant='baseline' 只表示"具名全 ID 输出解码"；candidate 提示由 prompt_messages 提供。
        return runner.Facade(llm, base_messages, prompt_messages, refs, 'baseline', record)


def build_messages(group, variant):
    compact = group['compact']
    refs = legacy_protocol.validate_refs([e['event_id'] for e in compact['events']])
    user = json.dumps(compact, ensure_ascii=False, separators=(',', ':'))
    base_messages = [
        {'role': 'system', 'content': QUICK_PROMPT},
        {'role': 'user', 'content': user},
    ]
    prompt_messages = [
        {'role': 'system', 'content': prompt_for(variant)},
        {'role': 'user', 'content': user},
    ]
    return {
        'compact': compact,
        'refs': refs,
        'base_messages': base_messages,
        'prompt_messages': prompt_messages,
    }


async def default_sample_runner(ctx):
    """单样本：一次 NI.quick 付费调用 + 同输入 cache 复读；依赖均为原设施。"""
    group, variant, phase, row = ctx.group, ctx.variant, ctx.phase, ctx.row
    rt, budget, usage_store, llm = ctx.runtime, ctx.budget, ctx.usage_store, ctx.llm
    built = build_messages(group, variant)
    payload = runner.provider_payload(MODEL, built['prompt_messages'])
    facade = rt.facade(llm, built['base_messages'], built['prompt_messages'], built['refs'], row)
    store = rt.sample_store(Path(ctx.out) / 'samples' / ('%s-%02d' % (phase, row['slot'])))
    ni = rt.ni(SimpleNamespace(store=store, llm=facade, budget=budget))
    frozen_events = group['events']

    async def events_override(symbol, **kwargs):
        if symbol != group['symbol']:
            _fail('unexpected_symbol', 'symbol')
        return copy.deepcopy(frozen_events)

    ni.events = events_override
    before_ids = runner.usage_ids(usage_store)
    started = time.monotonic()
    saved = None
    usages = []
    elapsed = None
    job = {'id': None}
    gates = {'protocol': False, 'coverage': False, 'social': False}
    violations = []
    coverage_note = None
    cache = None
    failure = None
    try:
        job = await ni.quick(group['symbol'], [])
        await ni.workers[job['id']]
        saved = ni.store.snapshot(job['id'])
        elapsed = round((time.monotonic() - started) * 1000, 3)
        usages = runner.new_usage(usage_store, before_ids)
        gates, violations, coverage_note = runner.evaluate_sample(group, saved)
        if saved.get('status') == 'completed' and all(gates.values()):
            cache_started = time.monotonic()
            cached = await ni.quick(group['symbol'], [])
            cache = {
                'hit': cached.get('cache_hit') is True,
                'same_id': cached.get('id') == job['id'],
                'extra_calls': max(0, len(runner.usage_ids(usage_store) - before_ids) - len(usages)),
                'ms': round((time.monotonic() - cache_started) * 1000, 3),
            }
    except Exception as exc:
        failure = type(exc).__name__
    finally:
        if elapsed is None:
            elapsed = round((time.monotonic() - started) * 1000, 3)
        try:
            await ni.close()
        except Exception:
            pass

    row['end_to_end_ms'] = elapsed
    row['job_id'] = job.get('id')
    row['finished_at'] = now()
    row['usage'] = usages[0].get('usage') if len(usages) == 1 else None
    row['usage_record'] = usages[0] if len(usages) == 1 else None
    row['usage_count'] = len(usages)
    row['output_tokens'] = (row['usage'] or {}).get('completion_tokens')
    row['reservation_id'] = (row['usage_record'] or {}).get('budget_reservation_id')
    if saved is not None:
        row['timings'] = saved.get('timings')
        row['coverage'] = {
            k: (saved.get('coverage') or {}).get(k)
            for k in ('status', 'expected_events', 'model_events', 'missing_event_ids')
        }
        row['result'] = saved.get('result')
        row['model_result'] = saved.get('model_result')
        row['error'] = saved.get('error')
    elif failure is not None:
        row['error'] = failure
    row['gates'] = gates
    row['social_violations'] = violations
    row['coverage_note'] = coverage_note
    row['cache'] = cache
    row['provider_payload_sha256'] = digest(payload)
    row['output_format'] = 'named_full_event_ids'
    row['facade_variant'] = 'baseline-decode-only'
    row['prompt_sha256'] = prompt_sha256(variant)

    if saved is None or saved.get('status') != 'completed':
        row['status'] = 'failed'
    elif not all(gates.values()):
        row['status'] = 'failed' if variant == 'baseline' else 'eliminated'
    elif len(usages) != 1:
        row['status'] = 'failed'
        row['error'] = 'usage_count_mismatch'
    elif not cache_ok(cache):
        row['status'] = 'failed'
        row['error'] = 'cache_reread_mismatch'
    else:
        row['status'] = 'completed'
    return row


# ---------------------------------------------------------------- phase state
def plan_sha256(plan):
    return digest(plan)


def _new_phase(phase, plan):
    rows = []
    for slot in plan['schedule'][phase]:
        rows.append({
            'slot': slot['slot'],
            'round': slot['round'],
            'group': slot['group'],
            'variant': slot['variant'],
            'probe': bool(slot['probe']),
            'status': 'planned',
        })
    return {
        'schema': PHASE_SCHEMA,
        'phase': phase,
        'status': 'running',
        'experiment': EXPERIMENT,
        'protocol_version': PROTOCOL_VERSION,
        'candidate': CANDIDATE,
        'started_at': now(),
        'finished_at': None,
        'stop_reason': None,
        'fingerprint': {
            'plan_sha256': plan_sha256(plan),
            'frozen_sha256': plan.get('frozen_sha256'),
            'calls_planned': len(rows),
        },
        'samples': rows,
    }


def _skip_remaining(state, reason):
    for row in state['samples']:
        if row['status'] == 'planned':
            row['status'] = 'skipped'
            row['skip_reason'] = reason


def _finish(out, phase, state, reason):
    state['status'] = 'finished'
    state['finished_at'] = now()
    state['stop_reason'] = reason
    write_json(Path(out) / PHASE_FILES[phase], state)


def _summarize(state):
    counts = {}
    for row in state['samples']:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    return {
        'phase': state['phase'],
        'status': state['status'],
        'stop_reason': state.get('stop_reason'),
        'counts': counts,
        'calls': sum(1 for row in state['samples'] if row['status'] not in ('planned', 'skipped')),
    }


def _checked_budget_state(budget):
    try:
        return runner.check_budget_state(budget)
    except runner.LabError:
        _fail('ledger_policy_rejected', 'ledger')


def _checked_committed(budget):
    try:
        return runner.committed(budget)
    except Exception:
        _fail('ledger_unreadable', 'ledger')


def _load_review(out, plan_sha, phase):
    if phase not in REVIEW_FILES:
        return None
    path = Path(out) / REVIEW_FILES[phase]
    if not path.is_file():
        _fail('review_missing', REVIEW_FILES[phase])
    data = read_json(path)
    if not isinstance(data, dict):
        _fail('review_invalid', REVIEW_FILES[phase])
    if data.get('approved') is not True:
        _fail('review_not_approved', REVIEW_FILES[phase])
    if data.get('plan_hash') != plan_sha:
        _fail('review_plan_mismatch', REVIEW_FILES[phase])
    return data


def _require_previous_phase(out, phase, plan):
    previous = {'screen': 'probe', 'confirm': 'screen'}.get(phase)
    if previous is None:
        return
    path = Path(out) / PHASE_FILES[previous]
    if not path.is_file():
        _fail('previous_phase_missing', PHASE_FILES[previous])
    state = read_json(path)
    if not isinstance(state, dict) or state.get('status') != 'finished':
        _fail('previous_phase_unfinished', PHASE_FILES[previous])
    if (state.get('schema') != PHASE_SCHEMA or state.get('phase') != previous
            or (state.get('fingerprint') or {}).get('plan_sha256') != plan_sha256(plan)):
        _fail('previous_phase_mismatch', PHASE_FILES[previous])
    rows = state.get('samples')
    expected = plan['schedule'][previous]
    if (state.get('stop_reason') != 'sequence_done' or not isinstance(rows, list)
            or len(rows) != len(expected)
            or any(not _sample_ok(row) or row.get('usage_count') != 1 for row in rows)
            or any(any(row.get(key) != slot[key] for key in ('slot', 'group', 'round', 'variant'))
                   for row, slot in zip(rows, expected))):
        _fail('previous_phase_ineligible', PHASE_FILES[previous])


async def run_phase(out, ledger, phase, *, execute=False, runtime=None, sample_runner=None,
                    stdin=None):
    """执行一个阶段；默认 dry-run，只有 ``execute=True`` 才可能产生收费调用。"""
    out, ledger = guard_paths(out, ledger)
    plan_path = out / 'plan.json'
    frozen_path = out / 'frozen-input.json'
    if not plan_path.is_file() or not frozen_path.is_file():
        _fail('plan_or_frozen_missing', 'out')
    plan = read_json(plan_path)
    frozen = read_json(frozen_path)
    groups = verify_plan(plan, frozen, phase, out=out, ledger=ledger)
    if execute:
        _load_review(out, plan_sha256(plan), phase)
        _require_previous_phase(out, phase, plan)
        if (out / PHASE_FILES[phase]).exists():
            _fail('phase_already_exists', PHASE_FILES[phase])
    rt = runtime or Runtime()
    group_map = {g['name']: g for g in groups}
    state = _new_phase(phase, plan)
    observed = None
    budget = None
    llm = None
    try:
        if execute:
            # 先落 running 状态：即使随后余额/预算检查失败也会被 finalize 成终态。
            write_json(out / PHASE_FILES[phase], state)
        try:
            cfg = rt.check_provider()
        except runner.LabError:
            _fail('provider_invalid', 'provider')
        budget = rt.budget(ledger)
        usage_store = rt.usage_store(ledger)
        if execute:
            llm = rt.llm(usage_store, budget)
            budget_gate(_checked_budget_state(budget), _checked_committed(budget), Decimal(0))
            try:
                observed = await rt.balance()
            except runner.LabError:
                _fail('balance_unavailable', 'balance')
            write_json(out / ('balance-' + phase + '.json'), observed)
        estimated_total = Decimal(0)
        planned_count = 0
        for slot in plan['schedule'][phase]:
            row = next(r for r in state['samples'] if r['slot'] == slot['slot'])
            if row['status'] != 'planned':
                continue
            try:
                check_contract(plan['runtime_contract'], source_contract())
            except NamedLabError:
                state['contract_error'] = 'code_drift'
                _skip_remaining(state, 'contract_drift')
                if execute:
                    _finish(out, phase, state, 'contract_drift')
                    return _summarize(state)
                _fail('contract_drift', 'execution source')
            group = group_map[slot['group']]
            variant = slot['variant']
            built = build_messages(group, variant)
            payload = runner.provider_payload(MODEL, built['prompt_messages'])
            estimate = budget.estimate(MODEL, payload, max_tokens=payload['max_tokens'],
                                       base=cfg['base'])
            if estimate is None:
                _skip_remaining(state, 'unknown_pricing')
                if execute:
                    _finish(out, phase, state, 'unknown_pricing')
                _fail('unknown_pricing', 'estimate')
            if not execute:
                estimated_total += estimate
                planned_count += 1
                continue
            if not 0 <= time.time() - observed['epoch'] < BALANCE_MAX_AGE_SECONDS:
                _skip_remaining(state, 'balance_stale')
                _finish(out, phase, state, 'balance_stale')
                return _summarize(state)
            prior = _checked_committed(budget)
            budget_gate(_checked_budget_state(budget), prior, estimate)
            row.update({
                'status': 'started',
                'started_at': now(),
                'symbol': group['symbol'],
                'case_ids': group['case_ids'],
                'event_ids': [e['event_id'] for e in group['events']],
                'refs': list(built['refs']),
                'model_messages_hash': digest(built['prompt_messages']),
                'input_compact_hash': digest(built['compact']),
                'group_hash': plan['group_hashes'][group['name']],
                'message_bytes': {
                    'system': len(built['prompt_messages'][0]['content'].encode()),
                    'user': len(built['prompt_messages'][1]['content'].encode()),
                    'total': sum(len(m['content'].encode()) for m in built['prompt_messages']),
                },
                'estimate_cny': str(estimate),
                'ledger_committed_before_cny': str(prior),
                'manual_review_required': group['manual_review'],
                'manual_review_reason': group.get('manual_review_reason'),
                'model': MODEL,
                'max_tokens': OUTPUT_CEILING,
                'prompt_version': QUICK_PROMPT_VERSION,
                'experiment': EXPERIMENT,
                'protocol_version': PROTOCOL_VERSION,
                'experiment_protocol_version': PROTOCOL_VERSION,
                'prompt_sha256': prompt_sha256(variant),
                'provider_payload_sha256': digest(payload),
            })
            write_json(out / PHASE_FILES[phase], state)
            ctx = SimpleNamespace(
                group=group, variant=variant, phase=phase, row=row, out=out,
                budget=budget, usage_store=usage_store, llm=llm, runtime=rt, cfg=cfg,
                messages=built['prompt_messages'], base_messages=built['base_messages'],
                refs=built['refs'], compact=built['compact'],
            )
            await (sample_runner or default_sample_runner)(ctx)
            write_json(out / PHASE_FILES[phase], state)
            write_json(out / ('ledger-' + phase + '.json'), budget.status())
            summary = {k: row.get(k) for k in ('slot', 'group', 'variant', 'status',
                                               'end_to_end_ms', 'error')}
            print(json.dumps(summary, ensure_ascii=False), flush=True)
            if row['status'] != 'completed':
                _skip_remaining(state, 'baseline_gate_failed' if variant == 'baseline'
                                else 'candidate_gate_failed')
                _finish(out, phase, state, 'sequence_stopped')
                return _summarize(state)
        if not execute:
            return {
                'dry_run': True,
                'phase': phase,
                'planned_calls': planned_count,
                'reservation_total_cny': str(estimated_total),
                'executed': False,
            }
        _finish(out, phase, state, 'sequence_done')
        return _summarize(state)
    except BaseException:
        if execute and state.get('status') != 'finished':
            for row in state['samples']:
                if row['status'] == 'started':
                    row['status'] = 'interrupted'
            _skip_remaining(state, 'phase_interrupted')
            _finish(out, phase, state, 'phase_interrupted')
        raise
    finally:
        if llm is not None:
            try:
                await llm.close()
            except Exception:
                pass
        if execute and budget is not None:
            try:
                write_json(out / ('ledger-' + phase + '.json'), budget.status())
            except Exception:
                pass


# ---------------------------------------------------------------- analysis
def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _sample_ok(row):
    if not isinstance(row, dict) or row.get('status') != 'completed':
        return False
    gates = row.get('gates') or {}
    return all(gates.get(key) is True for key in GATE_KEYS) and cache_ok(row.get('cache'))


def _metric(row, name):
    if name == 'ms':
        value = row.get('end_to_end_ms')
    elif name == 'output_tokens':
        value = row.get('output_tokens')
    elif name in ('response_body_ms', 'response_headers_ms'):
        value = (row.get('timings') or {}).get(name)
    elif name == 'input_user_bytes':
        value = (row.get('message_bytes') or {}).get('user')
    elif name == 'input_system_bytes':
        value = (row.get('message_bytes') or {}).get('system')
    else:
        value = None
    return value if _is_number(value) else None


def pair_stats(rows, groups, rounds):
    """按 (group, round) 配对；组内先取 C/B 比值中位，再取 7 组中位。"""
    index = {}
    issues = []
    for row in rows:
        if not isinstance(row, dict):
            issues.append('sample_invalid')
            continue
        key = (row.get('group'), row.get('round'), row.get('variant'))
        if key in index:
            issues.append('sample_duplicate')
            continue
        index[key] = row
    metrics = ('ms', 'output_tokens', 'response_body_ms', 'response_headers_ms',
               'input_user_bytes', 'input_system_bytes')
    groups_out = {}
    pairs = 0
    for group in groups:
        per_group = {name: [] for name in metrics}
        for rnd in rounds:
            baseline = index.get((group, rnd, 'baseline'))
            candidate = index.get((group, rnd, 'candidate'))
            if baseline is None or candidate is None:
                issues.append('pair_missing')
                continue
            if not _sample_ok(baseline) or not _sample_ok(candidate):
                issues.append('sample_ineligible')
                continue
            pairs += 1
            for name in metrics:
                left, right = _metric(baseline, name), _metric(candidate, name)
                if left is None or right is None:
                    issues.append('metric_missing')
                    continue
                per_group[name].append(right / left)
        groups_out[group] = {
            name + '_ratio': (median(per_group[name]) if per_group[name] else None)
            for name in metrics
        }
    overall = {}
    for name in metrics:
        values = [groups_out[group][name + '_ratio'] for group in groups
                  if groups_out[group][name + '_ratio'] is not None]
        overall[name + '_ratio'] = median(values) if values else None
    expected_pairs = len(groups) * len(rounds)
    return {
        'expected_samples': expected_pairs * 2,
        'samples': len(rows),
        'pairs': pairs,
        'groups': groups_out,
        'overall': overall,
        'issues': sorted(set(issues)),
        'eligible': not issues and pairs == expected_pairs,
    }


def _load_manual_review(path, plan_sha, groups):
    if path is None:
        return {'present': False, 'approved': False, 'plan_hash_match': False, 'groups': []}
    candidate = resolve_absolute(path, 'manual_review')
    if not candidate.is_file():
        return {'present': False, 'approved': False, 'plan_hash_match': False, 'groups': []}
    data = read_json(candidate)
    approved = isinstance(data, dict) and data.get('schema') == MANUAL_REVIEW_SCHEMA \
        and data.get('approved') is True
    listed = data.get('groups') if isinstance(data, dict) else None
    listed = [name for name in listed if isinstance(name, str)] if isinstance(listed, list) else []
    return {
        'present': True,
        'approved': bool(approved),
        'plan_hash_match': isinstance(data, dict) and data.get('plan_hash') == plan_sha,
        'groups': listed,
        'all_groups': all(group in listed for group in groups),
    }


def analyze(out, manual_review=None):
    """读持久记录做配对统计；合同/源码漂移不影响历史结果读取。"""
    out = resolve_absolute(out, 'out')
    plan = read_json(out / 'plan.json')
    frozen = read_json(out / 'frozen-input.json')
    groups = _preflight(preflight.check_frozen,
                        {'frozen_sha256': plan.get('frozen_sha256'),
                         'group_hashes': plan.get('group_hashes'),
                         'groups': plan.get('groups')},
                        frozen, validate_refs=legacy_protocol.validate_refs)
    names = [group['name'] for group in groups]
    plan_sha = plan_sha256(plan)

    def load(phase):
        path = out / PHASE_FILES[phase]
        if not path.is_file():
            return None
        try:
            state = runner.read_json(path)
        except (OSError, ValueError):
            return None
        return state if isinstance(state, dict) else None

    probe, screen, confirm = load('probe'), load('screen'), load('confirm')
    probe_rows = probe.get('samples', []) if probe else []
    screen_rows = screen.get('samples', []) if screen else []
    confirm_rows = confirm.get('samples', []) if confirm else []
    screen_pairs = pair_stats(merged_screen_pairs(screen_rows, probe_rows), names, SCREEN_ROUNDS)
    confirm_pairs = pair_stats(confirm_rows, names, CONFIRM_ROUNDS)
    review = _load_manual_review(manual_review, plan_sha, names)
    manual_ok = review['approved'] and review['plan_hash_match'] and review['all_groups']

    reasons = []
    for phase_name, state in (('probe', probe), ('screen', screen), ('confirm', confirm)):
        if state and (state.get('schema') != PHASE_SCHEMA
                      or state.get('phase') != phase_name
                      or (state.get('fingerprint') or {}).get('plan_sha256') != plan_sha):
            reasons.append(phase_name + '_plan_mismatch')
    if not probe or probe.get('status') != 'finished':
        reasons.append('probe_incomplete')
    if not screen or screen.get('status') != 'finished':
        reasons.append('screen_incomplete')
    if not confirm or confirm.get('status') != 'finished':
        reasons.append('confirm_incomplete')
    if screen_pairs['samples'] != SCREEN_MERGED_SAMPLES:
        reasons.append('screen_sample_count')
    if confirm_pairs['samples'] != CONFIRM_SAMPLES:
        reasons.append('confirm_sample_count')
    if not screen_pairs['eligible']:
        reasons.append('screen_ineligible')
    if not confirm_pairs['eligible']:
        reasons.append('confirm_ineligible')
    if not manual_ok:
        reasons.append('manual_review_missing')

    overall = confirm_pairs['overall']
    ratio = overall.get('ms_ratio')
    improvement = ratio is not None and ratio <= IMPROVEMENT_THRESHOLD
    no_regression = all(
        (confirm_pairs['groups'][group].get('ms_ratio') is None
         or confirm_pairs['groups'][group]['ms_ratio'] <= REGRESSION_THRESHOLD)
        for group in names)
    production_eligible = not reasons and improvement and no_regression
    return {
        'schema': ANALYSIS_SCHEMA,
        'generated_at': now(),
        'plan_sha256': plan_sha,
        'manual_review': review,
        'screen': screen_pairs,
        'confirm': confirm_pairs,
        'verdict': {
            'eligible': not reasons,
            'reasons': reasons,
            'improvement_10_percent': improvement,
            'no_group_regression_over_10_percent': no_regression,
            'production_eligible': production_eligible,
            'note': '只有人工全部通过、总体改善且无组退化才具备讨论生产采用的资格；'
                    '仍由 Codex 决定，本工具不自动改生产。',
        },
    }


# ---------------------------------------------------------------- CLI
def main(argv=None):
    parser = argparse.ArgumentParser(description='Named-JSON dedup lab (offline by default)')
    sub = parser.add_subparsers(dest='command', required=True)

    prep = sub.add_parser('prepare')
    prep.add_argument('--frozen', required=True)
    prep.add_argument('--out', required=True)
    prep.add_argument('--ledger', required=True)

    run = sub.add_parser('run')
    run.add_argument('--out', required=True)
    run.add_argument('--ledger', required=True)
    run.add_argument('--phase', required=True, choices=list(PHASES))
    run.add_argument('--execute', action='store_true')

    ana = sub.add_parser('analyze')
    ana.add_argument('--out', required=True)
    ana.add_argument('--manual-review')
    ana.add_argument('--report')

    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            payload = prepare(args.frozen, args.out, args.ledger)
        elif args.command == 'run':
            payload = asyncio.run(run_phase(args.out, args.ledger, args.phase,
                                            execute=args.execute))
        else:
            payload = analyze(args.out, args.manual_review)
            if args.report:
                write_json(resolve_absolute(args.report, 'report'), payload)
        print(json.dumps(payload, ensure_ascii=False), flush=True)
    except NamedLabError as error:
        print(json.dumps({'stopped': True, 'error': str(error), 'code': error.code,
                          'field': error.field, 'no_automatic_retry': True},
                         ensure_ascii=False), flush=True)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        print(json.dumps({'stopped': True, 'error': 'interrupted',
                          'no_automatic_retry': True}, ensure_ascii=False), flush=True)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
