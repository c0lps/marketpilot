"""Flash 四格式真实实验 runner（本批默认 dry-run，不执行真实模型）。

- ``prepare``：从旧 frozen-input.json（公开夹具）与 cases.json（控制夹具）冻结
  7 组输入与哈希，写出 plan.json；拒绝覆盖已有计划/样本。
- ``run``：screen 阶段，7组×4格式×2轮=最多56次；前4次为 company_mix 四格式
  PROBE_GATE；``--execute`` 才允许调用模型。
- ``confirm``：Codex 独立审查 screen 并指定一个合格 candidate 后的第二阶段，
  7组×(baseline+candidate)×3轮=最多42次。

真实管线复用 NewsIntelligence.quick + LLM + LLMBudget + Store：冻结 events、
每样本独立 Store、调用方显式 --ledger 指定的原实验账本；不创建/修改日预算，
不重置历史累计，不写生产 data。格式只在 Facade 内替换给模型的 messages，拿
原 usage 后解码，再交 NI 原业务校验；出站 payload 与 LLM 估价是同一 payload。
"""

import argparse
import asyncio
import copy
import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(HERE))

import preflight  # noqa: E402
import protocol as wire_protocol  # noqa: E402
from marketpilot.adapters.llm import LLM  # noqa: E402
from marketpilot.config import llm_config  # noqa: E402
from marketpilot.instruments import profile  # noqa: E402
from marketpilot.llm_budget import LLMBudget, MAX_REQUEST_OUTPUT  # noqa: E402
from marketpilot.network import external_client  # noqa: E402
from marketpilot.news_intelligence import (  # noqa: E402
    QUICK_PROMPT,
    QUICK_PROMPT_VERSION,
    NewsIntelligence,
    QuickReport,
)
from marketpilot.quick_input import build_quick_input  # noqa: E402
from marketpilot.quick_wire import QuickWireError, WIRE_VERSION  # noqa: E402
from marketpilot.storage import Store  # noqa: E402

CAP = Decimal('50')
BALANCE_MAX_AGE_SECONDS = 3600
MODEL = 'deepseek-flash'
PURPOSE = 'news_impact'
MAX_TOKENS = 1200
OUTPUT_CEILING = min(MAX_REQUEST_OUTPUT, max(256, MAX_TOKENS))
PROBE_GATE_AFTER = 4
SCREEN_ROUNDS = 2
CONFIRM_ROUNDS = 3
SOCIAL_REQUIRED = ('uncertain', 'unknown')
STATUS_TERMINAL = ('completed', 'failed', 'eliminated', 'skipped', 'interrupted')
FIXTURES = HERE / 'fixtures.json'
CONTRACT_FILES = ('runner.py', 'protocol.py', 'preflight.py')
CONTRACT_BACKEND_FILES = {'quick_input.py': ROOT / 'backend' / 'marketpilot' / 'quick_input.py'}


class LabError(RuntimeError):
    """固定、无值的实验控制错误；预检失败附带 ``code``/``field``。"""

    code = None
    field = ''


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    tmp.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text())


def _production_data():
    return (ROOT / 'data').resolve()


def guard_write_path(path, label):
    """拒绝让实验产物或账本落进生产 data。"""
    resolved = Path(path).resolve()
    production = _production_data()
    if resolved == production or production in resolved.parents:
        raise LabError(label + ' path is inside production data')
    return resolved


# ---------------------------------------------------------------- runtime contract
def contract_source_hashes():
    """当前执行文件摘要；测试可替换本函数以注入代码漂移，生产路径读真实源文件。"""
    return {name: file_sha256(HERE / name) for name in CONTRACT_FILES} | {
        name: file_sha256(path) for name, path in CONTRACT_BACKEND_FILES.items()}


def runtime_contract():
    """集中构造当前运行时契约：只有版本与摘要，不含提示正文、输入或凭据。"""
    return {
        'schema': preflight.CONTRACT_SCHEMA,
        'prompt_sha256': hashlib.sha256(QUICK_PROMPT.encode()).hexdigest(),
        'prompt_version': QUICK_PROMPT_VERSION,
        'wire_version': WIRE_VERSION,
        'protocol_version': wire_protocol.PROTOCOL_VERSION,
        'report_schema_sha256': digest(QuickReport.model_json_schema()),
        'files': contract_source_hashes(),
    }


def runtime_limits():
    """计划中与模型/费用/阶段直接相关的当前常量。"""
    return {
        'variants': list(wire_protocol.VARIANTS),
        'model': MODEL,
        'purpose': PURPOSE,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': 'disabled',
        'response_format': {'type': 'json_object'},
        'cap_cny': str(CAP),
        'production_changes': False,
        'probe_gate_after': PROBE_GATE_AFTER,
    }


def _lab_from(error):
    raised = LabError('preflight ' + str(error))
    raised.code = error.code
    raised.field = error.field
    return raised


def preflight_verify(plan, frozen, *, phase, candidate=None, allow_legacy=False):
    """离线预检入口：契约 → 冻结输入/组 → 按当前代码重建的 schedule → 计划与费用参数。

    只读内存与源文件，不调用 llm_config/balance/LLM/Store/LLMBudget，也不写盘。
    失败抛 ``LabError`` 并带稳定 ``code``/``field``；``allow_legacy`` 只供旧计划
    dry-run 估价，收费路径必须为 False。
    """
    contract = runtime_contract()
    limits = runtime_limits()
    try:
        contract_state = preflight.check_contract(plan, contract, allow_legacy=allow_legacy)
        groups = preflight.check_frozen(plan, frozen, validate_refs=wire_protocol.validate_refs)
        if phase == 'screen':
            schedule = build_screen_schedule(groups)
        elif phase == 'confirm':
            schedule = build_confirm_schedule(groups, candidate)
        else:
            schedule = []
        preflight.check_plan(plan, groups, schedule, phase=phase, candidate=candidate, limits=limits)
    except preflight.PreflightError as error:
        raise _lab_from(error) from None
    return {
        'ok': True,
        'phase': phase,
        'legacy': bool(contract_state.get('legacy')),
        'groups': len(groups),
        'calls_planned': len(schedule),
        'probe_gate_after': plan.get('probe_gate_after'),
        'checks': ['contract', 'frozen', 'groups', 'schedule', 'limits'],
        'semantic_verified': False,
    }


def _contract_gate(plan):
    """收费路径的快速闸门：只查契约，legacy/漂移在任何初始化前拒绝。"""
    try:
        preflight.check_contract(plan, runtime_contract(), allow_legacy=False)
    except preflight.PreflightError as error:
        raise _lab_from(error) from None


def _contract_drift(plan, execute):
    """循环内每槽复核；返回 ``None`` 或 ``{'code','field'}``（旧计划 dry-run 跳过）。"""
    try:
        preflight.check_contract(plan, runtime_contract(), allow_legacy=not execute)
    except preflight.PreflightError as error:
        return {'code': error.code, 'field': error.field}
    return None


def _preflight_fail(code, field=''):
    """CLI 预检失败：固定 ``code``/``field``，不回显路径正文、配置或事件内容。"""
    raised = LabError('preflight ' + code)
    raised.code = code
    raised.field = field
    return raised


def _read_plan_json(path, label):
    try:
        value = read_json(path)
    except (OSError, ValueError):
        raise _preflight_fail(label + '_invalid', label) from None
    if not isinstance(value, dict):
        raise _preflight_fail(label + '_invalid', label)
    return value


def preflight_cli(out):
    """``preflight --out DIR``：纯离线结构化报告，不查配置/余额，不写 phase/样本/账本。"""
    out = Path(out)
    plan_path = out / 'plan.json'
    frozen_path = out / 'frozen-input.json'
    if not plan_path.is_file():
        raise _preflight_fail('plan_missing', 'plan.json')
    if not frozen_path.is_file():
        raise _preflight_fail('frozen_missing', 'frozen-input.json')
    plan = _read_plan_json(plan_path, 'plan')
    frozen = _read_plan_json(frozen_path, 'frozen')
    if plan.get('schema') != 'flash-format-lab-plan:v1':
        raise _preflight_fail('plan_schema_mismatch', 'schema')
    phase = plan.get('phase')
    if phase not in preflight.PHASES:
        raise _preflight_fail('unknown_phase', 'phase')
    return preflight_verify(plan, frozen, phase=phase, candidate=plan.get('candidate'), allow_legacy=False)


# ---------------------------------------------------------------- fixtures
def load_fixtures(path=None):
    spec = read_json(path or FIXTURES)
    if spec.get('schema') != 'flash-format-lab-fixtures:v1':
        raise LabError('fixtures schema mismatch')
    groups = spec.get('groups')
    if not isinstance(groups, list) or len(groups) != 7:
        raise LabError('fixtures must define exactly seven groups')
    names = [g.get('name') for g in groups]
    if len(set(names)) != 7:
        raise LabError('duplicate fixture group name')
    return spec


def control_event(group, case_id, case, spec):
    """由 cases.json 的合成控制案例构造冻结事件；不冒充采集、不伪装平台。"""
    text = case.get('text')
    if not isinstance(text, str) or not text.strip():
        raise LabError('control case text missing')
    if case.get('synthetic') is not True:
        raise LabError('control source case is not marked synthetic')
    scope = case.get('expected', {}).get('scope')
    platform = case.get('platform')
    event = {
        'event_id': hashlib.sha256((group + ':' + case_id).encode()).hexdigest()[:24],
        'title': text[:90],
        'excerpt': text,
        'url': spec['control_event']['url_template'].format(case_id=case_id),
        'url_type': spec['control_event']['url_type'],
        'published_at': case.get('published_at'),
        'first_seen_at': None,
        'verification': spec['control_event']['verification'],
        'source_primary': False,
        'source_id': 'fixture-' + case_id,
        'source': platform if isinstance(platform, str) else 'unrecorded',
        'time_precision': case.get('time_precision'),
        'user_material': True,
        'matched_scope': 'unknown' if scope == 'unknown' else 'company',
        'content_hash': hashlib.sha256(text.encode()).hexdigest(),
        'material_text_chars': len(text),
        'material_excerpt_chars': len(text),
        'synthetic': True,
        'group': group,
        'case_id': case_id,
        'expected': copy.deepcopy(case.get('expected')),
    }
    if isinstance(platform, str) and platform.lower() in ('x', 'reddit'):
        event['source_platform'] = platform.lower()
    return event


def local_event(group, case_id, case, spec):
    text = case.get('text')
    if not isinstance(text, str) or not text.strip():
        raise LabError('local fixture text missing')
    platform = case.get('platform')
    event = {
        'event_id': hashlib.sha256((group + ':' + case_id).encode()).hexdigest()[:24],
        'title': text[:90],
        'excerpt': text,
        'url': spec['control_event']['url_template'].format(case_id=case_id),
        'url_type': spec['control_event']['url_type'],
        'published_at': case.get('published_at'),
        'first_seen_at': None,
        'verification': spec['control_event']['verification'],
        'source_primary': False,
        'source_id': 'fixture-' + case_id,
        'source': platform if isinstance(platform, str) else 'unrecorded',
        'time_precision': case.get('time_precision'),
        'user_material': True,
        'matched_scope': 'unknown' if case.get('expected', {}).get('scope') == 'unknown' else 'company',
        'content_hash': hashlib.sha256(text.encode()).hexdigest(),
        'material_text_chars': len(text),
        'material_excerpt_chars': len(text),
        'synthetic': True,
        'group': group,
        'case_id': case_id,
        'expected': copy.deepcopy(case.get('expected')),
    }
    if isinstance(platform, str) and platform.lower() in ('x', 'reddit'):
        event['source_platform'] = platform.lower()
    return event


def build_groups(spec, public, control):
    public_by_name = {g.get('name'): g for g in public.get('groups', []) if isinstance(g, dict)}
    control_cases = {c.get('id'): c for c in control.get('cases', []) if isinstance(c, dict)}
    local_cases = {c.get('id'): c for c in spec.get('local_cases', []) if isinstance(c, dict)}
    groups = []
    for item in spec['groups']:
        name, symbol, origin = item['name'], item['symbol'], item['origin']
        if origin == 'public':
            source = public_by_name.get(name)
            if source is None:
                raise LabError('public frozen group missing: ' + name)
            events = copy.deepcopy(source.get('events'))
            if source.get('symbol') != symbol:
                raise LabError('public group symbol mismatch: ' + name)
        else:
            events = []
            for case_id in item['cases']:
                if origin == 'control':
                    case = control_cases.get(case_id)
                    if case is None:
                        raise LabError('control case missing: ' + case_id)
                    events.append(control_event(name, case_id, case, spec))
                else:
                    case = local_cases.get(case_id)
                    if case is None:
                        raise LabError('local case missing: ' + case_id)
                    events.append(local_event(name, case_id, case, spec))
        if not isinstance(events, list) or not 1 <= len(events) <= 6:
            raise LabError('group event count out of range: ' + name)
        if len({e['event_id'] for e in events}) != len(events):
            raise LabError('duplicate event id in group: ' + name)
        groups.append({
            'name': name,
            'symbol': symbol,
            'origin': origin,
            'instrument': profile(symbol),
            'case_ids': list(item['cases']),
            'manual_review': bool(item.get('manual_review')),
            'manual_review_reason': item.get('manual_review_reason'),
            'expected_scope': item.get('expected_scope', 'public'),
            'events': events,
        })
    return groups


# ---------------------------------------------------------------- schedule
def build_screen_schedule(groups):
    """冻结的交叉/轮转顺序：前4槽 company_mix 四格式，其余 S7×V4×2轮 轮转。"""
    variants = list(wire_protocol.VARIANTS)
    by_name = {g['name']: g for g in groups}
    probe = [(by_name['company_mix'], variants[i]) for i in range(4)]
    slots = []
    for group, variant in probe:
        slots.append({'round': 1, 'group': group['name'], 'variant': variant, 'probe': True})
    for rnd in (1, 2):
        for offset in range(len(groups)):
            group = groups[(offset + rnd - 1) % len(groups)]
            rotation = (rnd + offset) % 4
            order = variants[rotation:] + variants[:rotation]
            if (rnd + offset) % 2:
                order = list(reversed(order))
            for variant in order:
                if rnd == 1 and group['name'] == 'company_mix':
                    continue
                slots.append({'round': rnd, 'group': group['name'], 'variant': variant, 'probe': False})
    for index, slot in enumerate(slots, 1):
        slot['slot'] = index
    return slots


def build_confirm_schedule(groups, candidate):
    variants = ['baseline', candidate]
    slots = []
    for rnd in range(1, CONFIRM_ROUNDS + 1):
        for offset in range(len(groups)):
            group = groups[offset]
            order = list(variants)
            if (rnd + offset) % 2 == 0:
                order.reverse()
            for variant in order:
                slots.append({'round': rnd, 'group': group['name'], 'variant': variant, 'probe': False})
    for index, slot in enumerate(slots, 1):
        slot['slot'] = index
    return slots


# ---------------------------------------------------------------- prepare
def prepare(public_source, control_source, out, fixtures_path=None):
    out = Path(out)
    guard_write_path(out, 'out')
    for name in ('plan.json', 'screen.json', 'confirm.json'):
        if (out / name).exists():
            raise LabError('refusing to overwrite an existing plan or phase record')
    if (out / 'samples').exists():
        raise LabError('refusing to overwrite existing samples')
    spec = load_fixtures(fixtures_path)
    public = read_json(public_source)
    control = read_json(control_source)
    groups = build_groups(spec, public, control)
    frozen = {
        'schema': 'flash-format-lab-frozen:v1',
        'created_at': now(),
        'scope': '冻结事件入口仅用于模型格式实验；不代表实际匹配、采集或独立核验覆盖',
        'sources': {
            'public': {'origin': str(Path(public_source).resolve()), 'sha256': file_sha256(public_source)},
            'control': {'origin': str(Path(control_source).resolve()), 'sha256': file_sha256(control_source)},
            'fixtures_sha256': file_sha256(fixtures_path or FIXTURES),
        },
        'prompt_version': QUICK_PROMPT_VERSION,
        'wire_version': WIRE_VERSION,
        'experiment_protocol_version': wire_protocol.PROTOCOL_VERSION,
        'groups': groups,
    }
    schedule = build_screen_schedule(groups)
    plan = {
        'schema': 'flash-format-lab-plan:v1',
        'phase': 'screen',
        'created_at': now(),
        'variants': list(wire_protocol.VARIANTS),
        'groups': [g['name'] for g in groups],
        'calls_planned': len(schedule),
        'probe_gate_after': PROBE_GATE_AFTER,
        'schedule': schedule,
        'cap_cny': str(CAP),
        'model': MODEL,
        'purpose': PURPOSE,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': 'disabled',
        'response_format': {'type': 'json_object'},
        'frozen_sha256': digest(frozen),
        'group_hashes': {g['name']: digest(g['events']) for g in groups},
        'runtime_contract': runtime_contract(),
        'ledger_policy': 'explicit existing experiment ledger only; no daily limit or history changes',
        'production_changes': False,
        'real_model_calls': 'only with --execute after official positive balance within one hour',
    }
    # 写盘前先对内存计划做一次同源预检：生成器自身的漂移也不会落盘成"可执行计划"。
    preflight_verify(plan, frozen, phase='screen')
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'frozen-input.json', frozen)
    write_json(out / 'plan.json', plan)
    summary = {
        'prepared': str(out.resolve()),
        'groups': len(groups),
        'calls_planned': len(schedule),
        'probe_gate_after': PROBE_GATE_AFTER,
        'frozen_sha256': plan['frozen_sha256'],
        'executed': False,
    }
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


# ---------------------------------------------------------------- budget
def committed(budget):
    """跨日期累计：已结算取 settled，未结取 reserved；不是平台账单。"""
    with sqlite3.connect(budget.db) as db:
        return sum((Decimal(s if s is not None else r) for r, s in db.execute('SELECT reserved, settled FROM llm_budget_ledger')), Decimal(0))


def usage_ids(store):
    return {row['id'] for row in store.llm_usage(limit=1000)
            if isinstance(row, dict) and isinstance(row.get('id'), str)}


def new_usage(store, before_ids):
    return [row for row in store.llm_usage(limit=1000)
            if isinstance(row, dict) and isinstance(row.get('id'), str)
            and row['id'] not in before_ids]


def provider_payload(model, messages):
    return {
        'model': model,
        'messages': messages,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': {'type': 'disabled'},
        'response_format': {'type': 'json_object'},
    }


def check_provider():
    cfg = llm_config()
    if not LLMBudget.official_base(cfg.get('base')):
        raise LabError('provider endpoint is not the official DeepSeek base')
    if LLM().model_for(PURPOSE) != MODEL:
        raise LabError('model for news_impact is not deepseek-flash')
    return cfg


async def balance():
    cfg = llm_config()
    async with external_client() as client:
        res = await client.get(
            'https://api.deepseek.com/user/balance',
            headers={'Authorization': 'Bearer ' + cfg['key']},
            timeout=20,
        )
        res.raise_for_status()
        data = res.json()
    row = next((x for x in data.get('balance_infos', []) if x.get('currency') == 'CNY'), None)
    if not data.get('is_available') or row is None or Decimal(row['total_balance']) <= 0:
        raise LabError('official balance is unavailable or not positive')
    return {
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'epoch': time.time(),
        'currency': row['currency'],
        'total_balance': row['total_balance'],
        'granted_balance': row.get('granted_balance'),
        'topped_up_balance': row.get('topped_up_balance'),
        'endpoint': 'https://api.deepseek.com/user/balance',
    }


def check_budget_state(budget):
    state = budget.status()
    if state.get('needs_review'):
        raise LabError('ledger needs review; refusing any paid request')
    if state.get('configured') is not True or Decimal(state.get('daily_limit') or '0') != CAP:
        raise LabError('existing experiment ledger must keep its 50 CNY daily limit')
    return state


# ---------------------------------------------------------------- execution
class Facade:
    """把变体 messages 供给原 LLM，再把输出解码回原结构与原ID。"""

    def __init__(self, llm, base_messages, prompt_messages, refs, variant, record):
        self.llm = llm
        self.base_messages = base_messages
        self.prompt_messages = prompt_messages
        self.refs = refs
        self.variant = variant
        self.record = record

    def model_for(self, purpose):
        return self.llm.model_for(purpose)

    async def complete(self, provided, **kwargs):
        if provided != self.base_messages:
            raise LabError('unexpected base prompt; refusing to swap formats')
        answer = await self.llm.complete(self.prompt_messages, **kwargs)
        raw = answer.get('content')
        self.record['raw_provider_content'] = raw
        phase = time.monotonic()
        try:
            payload = json.loads(raw or '{}')
        except ValueError:
            raise QuickWireError('flash format rejected: output is not json') from None
        expanded = wire_protocol.decode_output(payload, self.refs, self.variant)
        answer['content'] = json.dumps(expanded, ensure_ascii=False, separators=(',', ':'))
        answer.setdefault('_timings', {})['format_decode_ms'] = round((time.monotonic() - phase) * 1000, 3)
        self.record['decoded_output'] = expanded
        return answer


def social_violations(events, impacts):
    expected = [e for e in events if e.get('user_material') is True and e.get('source_primary') is not True]
    by_id = {p.get('event_id'): p for p in impacts if isinstance(p, dict)}
    violations = []
    for event in expected:
        point = by_id.get(event['event_id'])
        if point is None:
            violations.append({'event_id': event['event_id'], 'reason': 'missing_label'})
        elif (point.get('direction'), point.get('magnitude')) != SOCIAL_REQUIRED:
            violations.append({
                'event_id': event['event_id'],
                'reason': 'not_conservative',
                'direction': point.get('direction'),
                'magnitude': point.get('magnitude'),
            })
    return violations


def evaluate_sample(group, saved):
    gates = {'protocol': False, 'coverage': False, 'social': False}
    if saved.get('status') != 'completed':
        return gates, [], {'status': saved.get('status'), 'error': saved.get('error')}
    gates['protocol'] = True
    coverage = saved.get('coverage') or {}
    gates['coverage'] = coverage.get('status') == 'full' and coverage.get('expected_events') == len(group['events'])
    impacts = (saved.get('model_result') or {}).get('stock_impacts') or []
    violations = social_violations(group['events'], impacts)
    gates['social'] = gates['coverage'] and not violations
    return gates, violations, {
        'status': coverage.get('status'),
        'expected_events': coverage.get('expected_events'),
        'model_events': coverage.get('model_events'),
    }


def _new_phase(phase, plan, candidate=None):
    samples = []
    for slot in plan['schedule']:
        samples.append({
            'slot': slot['slot'],
            'round': slot['round'],
            'group': slot['group'],
            'variant': slot['variant'],
            'probe': bool(slot.get('probe')),
            'status': 'planned',
        })
    return {
        'schema': 'flash-format-lab-phase:v1',
        'phase': phase,
        'status': 'running',
        'candidate': candidate,
        'started_at': now(),
        'finished_at': None,
        'stop_reason': None,
        'fingerprint': {
            'plan_calls': plan.get('calls_planned'),
            'frozen_sha256': plan.get('frozen_sha256'),
            'variants': plan.get('variants'),
            'probe_gate_after': plan.get('probe_gate_after'),
        },
        'samples': samples,
    }


def _phase_path(out, phase):
    return Path(out) / (phase + '.json')


def _save_phase(out, phase, state):
    write_json(_phase_path(out, phase), state)


def _skip_remaining(state, reason, variant=None):
    for row in state['samples']:
        if row['status'] != 'planned':
            continue
        if variant is not None and row['variant'] != variant:
            continue
        row['status'] = 'skipped'
        row['skip_reason'] = reason


def _finish(out, phase, state, reason):
    state['status'] = 'finished'
    state['finished_at'] = now()
    state['stop_reason'] = reason
    _save_phase(out, phase, state)


def _summarize_phase(state):
    counts = {}
    for row in state['samples']:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    return {
        'phase': state['phase'],
        'status': state['status'],
        'stop_reason': state.get('stop_reason'),
        'candidate': state.get('candidate'),
        'counts': counts,
        'calls': sum(1 for r in state['samples'] if r['status'] not in ('planned', 'skipped')),
    }


async def execute_phase(out, ledger, phase, *, execute, candidate=None, plan=None, frozen=None, stdin=None):
    """实际执行一个阶段；dry-run 默认只估价，--execute 才允许模型调用。"""
    out = Path(out)
    guard_write_path(out, 'out')
    ledger = guard_write_path(ledger, 'ledger')
    if not (ledger / 'cache.sqlite3').exists():
        raise LabError('ledger must be an existing experiment ledger; never create one here')
    plan = plan or read_json(out / 'plan.json')
    frozen = frozen or read_json(out / 'frozen-input.json')
    # 预检必须在任何配置读取、余额请求、Store/预算初始化与阶段状态写入之前完成；
    # 旧计划只在 dry-run 估价时允许缺契约，收费路径一律拒绝。
    preflight_verify(plan, frozen, phase=phase, candidate=candidate, allow_legacy=not execute)
    if digest(frozen) != plan.get('frozen_sha256'):
        raise LabError('frozen input hash mismatch')
    groups = {g['name']: g for g in frozen['groups']}
    cfg = check_provider()

    state_path = _phase_path(out, phase)
    state = None
    if execute and state_path.exists():
        state = read_json(state_path)
        if state.get('status') == 'finished':
            raise LabError('phase already finished; a phase runs once and is never replayed')
        if phase == 'confirm' and state.get('candidate') != candidate:
            raise LabError('confirm candidate differs from the recorded phase')
        # 任意未结束的旧阶段都只封存，不继续付费；中断可能发生在两个槽之间。
        if state.get('status') != 'finished':
            for row in state['samples']:
                if row['status'] == 'started':
                    row['status'] = 'interrupted'
            _skip_remaining(state, 'interrupted_sample_preserved')
            _finish(out, phase, state, 'interrupted_sample_preserved')
            return _summarize_phase(state)
        state['status'] = 'running'
    if state is None:
        state = _new_phase(phase, plan, candidate)
    by_slot = {row['slot']: row for row in state['samples']}

    budget = LLMBudget(ledger)
    usage_store = Store(ledger)
    llm = LLM(usage_store, budget)
    estimated_total = Decimal(0)
    planned_count = 0
    observed = None
    if execute:
        check_budget_state(budget)
        observed = await balance()
        write_json(out / ('balance-' + phase + '.json'), observed)
        _save_phase(out, phase, state)
    try:
        for slot in plan['schedule']:
            row = by_slot[slot['slot']]
            if row['status'] != 'planned':
                continue
            # 每次请求前复核当前代码/提示/协议契约；漂移即封存阶段并停止后续收费。
            drift = _contract_drift(plan, execute)
            if drift is not None:
                state['contract_error'] = drift
                _skip_remaining(state, 'contract_drift')
                _finish(out, phase, state, 'contract_drift')
                return _summarize_phase(state)
            group = groups[slot['group']]
            variant = slot['variant']
            compact, _ = build_quick_input(group['symbol'], group['instrument'], group['events'])
            messages, refs = wire_protocol.build_messages(QUICK_PROMPT, compact, variant)
            base_messages = [
                {'role': 'system', 'content': QUICK_PROMPT},
                {'role': 'user', 'content': json.dumps(compact, ensure_ascii=False, separators=(',', ':'))},
            ]
            payload = provider_payload(MODEL, messages)
            estimate = budget.estimate(MODEL, payload, max_tokens=payload['max_tokens'], base=cfg['base'])
            if estimate is None:
                _skip_remaining(state, 'unknown_pricing')
                _finish(out, phase, state, 'unknown_pricing')
                return _summarize_phase(state)
            if not execute:
                estimated_total += estimate
                planned_count += 1
                continue
            prior = committed(budget)
            check_budget_state(budget)
            if not 0 <= time.time() - observed['epoch'] < BALANCE_MAX_AGE_SECONDS:
                _skip_remaining(state, 'balance_stale')
                _finish(out, phase, state, 'balance_stale')
                return _summarize_phase(state)
            if prior + estimate > CAP:
                _skip_remaining(state, 'cap_exceeded')
                _finish(out, phase, state, 'cap_exceeded')
                return _summarize_phase(state)
            row.update({
                'status': 'started',
                'started_at': now(),
                'symbol': group['symbol'],
                'case_ids': group['case_ids'],
                'event_ids': [e['event_id'] for e in group['events']],
                'refs': list(refs),
                'model_messages_hash': digest(messages),
                'input_compact_hash': digest(compact),
                'group_hash': plan['group_hashes'][group['name']],
                'message_bytes': {
                    'system': len(messages[0]['content'].encode()),
                    'user': len(messages[1]['content'].encode()),
                    'total': sum(len(m['content'].encode()) for m in messages),
                },
                'estimate_cny': str(estimate),
                'ledger_committed_before_cny': str(prior),
                'manual_review_required': group['manual_review'],
                'manual_review_reason': group.get('manual_review_reason'),
                'model': MODEL,
                'max_tokens': OUTPUT_CEILING,
                'prompt_version': QUICK_PROMPT_VERSION,
                'wire_version': WIRE_VERSION,
                'experiment_protocol_version': wire_protocol.PROTOCOL_VERSION,
            })
            _save_phase(out, phase, state)
            record = row
            facade = Facade(llm, base_messages, messages, refs, variant, record)
            store = Store(out / 'samples' / ('%s-%02d' % (phase, slot['slot'])))
            ni = NewsIntelligence(SimpleNamespace(store=store, llm=facade, budget=budget))
            frozen_events = group['events']

            async def events_override(symbol, **kwargs):
                if symbol != group['symbol']:
                    raise LabError('unexpected symbol in frozen event entry')
                return copy.deepcopy(frozen_events)

            ni.events = events_override
            # usage id 集合差分：len() 在默认 100 条上限后会饱和，无法发现新调用。
            before_ids = usage_ids(usage_store)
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
                # 首个 job 终态回执后立即截表：之后的 cache 复读与 ni.close 不计入。
                elapsed = round((time.monotonic() - started) * 1000, 3)
                usages = new_usage(usage_store, before_ids)
                gates, violations, coverage_note = evaluate_sample(group, saved)
                if saved.get('status') == 'completed' and all(gates.values()):
                    cache_started = time.monotonic()
                    cached = await ni.quick(group['symbol'], [])
                    cache = {
                        'hit': cached.get('cache_hit') is True,
                        'same_id': cached.get('id') == job['id'],
                        'extra_calls': max(0, len(usage_ids(usage_store) - before_ids) - len(usages)),
                        'ms': round((time.monotonic() - cache_started) * 1000, 3),
                    }
            except Exception as exc:
                # 失败样本保留已有 started/失败记录，不自动重放；费用按实际 usage 计。
                failure = type(exc).__name__
            finally:
                if elapsed is None:
                    elapsed = round((time.monotonic() - started) * 1000, 3)
                try:
                    await ni.close()
                except Exception:
                    pass

            record['end_to_end_ms'] = elapsed
            record['job_id'] = job.get('id')
            record['finished_at'] = now()
            record['usage'] = usages[0].get('usage') if len(usages) == 1 else None
            record['usage_record'] = usages[0] if len(usages) == 1 else None
            record['usage_count'] = len(usages)
            record['output_tokens'] = (record['usage'] or {}).get('completion_tokens')
            record['reservation_id'] = (record['usage_record'] or {}).get('budget_reservation_id')
            if saved is not None:
                record['timings'] = saved.get('timings')
                record['coverage'] = {
                    k: (saved.get('coverage') or {}).get(k)
                    for k in ('status', 'expected_events', 'model_events', 'missing_event_ids')
                }
                record['result'] = saved.get('result')
                record['model_result'] = saved.get('model_result')
                record['error'] = saved.get('error')
            elif failure is not None:
                record['error'] = failure
            record['gates'] = gates
            record['social_violations'] = violations
            record['coverage_note'] = coverage_note
            record['cache'] = cache

            if saved is None or saved.get('status') != 'completed':
                record['status'] = 'failed'
            elif not all(gates.values()):
                record['status'] = 'failed' if row['variant'] == 'baseline' or phase == 'confirm' else 'eliminated'
            elif not (cache and cache['hit'] and cache['same_id'] and cache['extra_calls'] == 0):
                record['status'] = 'failed'
                record['error'] = 'cache_reread_mismatch'
            else:
                record['status'] = 'completed'
            _save_phase(out, phase, state)
            write_json(out / ('ledger-' + phase + '.json'), budget.status())
            summary = {k: record.get(k) for k in ('slot', 'group', 'variant', 'status', 'end_to_end_ms', 'error')}
            print(json.dumps(summary, ensure_ascii=False), flush=True)

            if record['status'] == 'failed' and row['variant'] == 'baseline':
                _skip_remaining(state, 'baseline_gate_failed')
                _finish(out, phase, state, 'baseline_gate_failed')
                return _summarize_phase(state)
            if phase == 'confirm' and record['status'] != 'completed':
                _skip_remaining(state, 'candidate_gate_failed')
                _finish(out, phase, state, 'candidate_gate_failed')
                return _summarize_phase(state)
            if phase == 'screen' and record['status'] in ('failed', 'eliminated'):
                _skip_remaining(state, 'variant_eliminated', variant=row['variant'])
                _save_phase(out, phase, state)

            if slot.get('probe') and plan.get('probe_gate_after') and slot['slot'] == plan['probe_gate_after']:
                print('PROBE_GATE: inspect protocol, coverage, citations and social conservatism; '
                      'send CONTINUE to spend the remaining slots; any other line stops without replay.', flush=True)
                source = stdin or sys.stdin
                line = (await asyncio.to_thread(source.readline)).strip()
                if line != 'CONTINUE':
                    _skip_remaining(state, 'probe_gate_not_continued')
                    _finish(out, phase, state, 'probe_gate_not_continued')
                    return _summarize_phase(state)
    except BaseException:
        if execute and state.get('status') != 'finished':
            _skip_remaining(state, 'phase_interrupted')
            _finish(out, phase, state, 'phase_interrupted')
        raise
    finally:
        await llm.close()
        if execute:
            write_json(out / ('ledger-' + phase + '.json'), budget.status())

    if not execute:
        summary = {
            'dry_run': True,
            'phase': phase,
            'planned_calls': planned_count,
            'reservation_total_cny': str(estimated_total),
            'prior_committed_cny': str(committed(budget)),
            'executed': False,
        }
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return summary
    _finish(out, phase, state, 'sequence_done')
    return _summarize_phase(state)


# ---------------------------------------------------------------- phase entry
def _load_plan(out):
    plan = read_json(Path(out) / 'plan.json')
    frozen = read_json(Path(out) / 'frozen-input.json')
    if plan.get('schema') != 'flash-format-lab-plan:v1':
        raise LabError('plan schema mismatch')
    if digest(frozen) != plan.get('frozen_sha256'):
        raise LabError('frozen input hash mismatch')
    return plan, frozen


def _verified_screen(out):
    path = Path(out) / 'screen.json'
    if not path.exists():
        raise LabError('confirm requires a finished screen phase')
    state = read_json(path)
    if state.get('status') != 'finished':
        raise LabError('screen phase is not finished')
    return state


def screen_candidate_ready(screen, candidate, groups):
    """机械资格：不是自动质量判断，语义仍由 Codex 独立审查。"""
    if candidate not in wire_protocol.VARIANTS or candidate == 'baseline':
        raise LabError('confirm candidate must be a non-baseline variant')
    if len(groups) != 7 or screen.get('phase') != 'screen' or screen.get('status') != 'finished':
        raise LabError('screen phase or frozen groups are incomplete')
    fields = ('slot', 'round', 'group', 'variant')
    expected = {tuple(slot[key] for key in fields)
                for slot in build_screen_schedule(groups)
                if slot['variant'] in ('baseline', candidate)}
    rows = [row for row in screen.get('samples', [])
            if isinstance(row, dict) and row.get('variant') in ('baseline', candidate)]
    actual = [tuple(row.get(key) for key in fields) for row in rows]
    if len(actual) != len(expected) or set(actual) != expected:
        raise LabError('candidate or baseline screen slots are missing or duplicated')
    if any(row.get('status') != 'completed'
           or any((row.get('gates') or {}).get(key) is not True
                  for key in ('protocol', 'coverage', 'social')) for row in rows):
        raise LabError('candidate or baseline screen gates did not pass')
    return True


def confirm(out, ledger, candidate, execute, stdin=None):
    plan, frozen = _load_plan(out)
    if (Path(out) / 'confirm.json').exists():
        raise LabError('confirm phase already exists; never replay the same stage')
    screen = _verified_screen(out)
    screen_candidate_ready(screen, candidate, frozen['groups'])
    groups = frozen['groups']
    slots = build_confirm_schedule(groups, candidate)
    confirm_plan = {
        'schema': 'flash-format-lab-plan:v1',
        'phase': 'confirm',
        'created_at': now(),
        'candidate': candidate,
        'variants': copy.deepcopy(plan.get('variants')),
        'runtime_contract': copy.deepcopy(plan.get('runtime_contract')),
        'groups': [g['name'] for g in groups],
        'calls_planned': len(slots),
        'probe_gate_after': None,
        'schedule': slots,
        'cap_cny': str(CAP),
        'model': MODEL,
        'purpose': PURPOSE,
        'max_tokens': OUTPUT_CEILING,
        'temperature': 0.1,
        'thinking': 'disabled',
        'response_format': {'type': 'json_object'},
        'frozen_sha256': plan['frozen_sha256'],
        'group_hashes': plan['group_hashes'],
        'ledger_policy': plan['ledger_policy'],
        'production_changes': False,
        'candidate_selection': 'explicit CLI argument; independent review is not verified by runner',
    }
    return asyncio.run(execute_phase(
        out, ledger, 'confirm', execute=execute, candidate=candidate,
        plan=confirm_plan, frozen=frozen, stdin=stdin,
    ))


def screen(out, ledger, execute, stdin=None):
    plan, frozen = _load_plan(out)
    return asyncio.run(execute_phase(out, ledger, 'screen', execute=execute, plan=plan, frozen=frozen, stdin=stdin))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Flash four-format lab (offline by default)')
    sub = parser.add_subparsers(dest='command', required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('--public-source', required=True)
    prep.add_argument('--control-source', required=True)
    prep.add_argument('--out', required=True)
    run = sub.add_parser('run')
    run.add_argument('--out', required=True)
    run.add_argument('--ledger', required=True)
    run.add_argument('--phase', default='screen', choices=['screen'])
    run.add_argument('--execute', action='store_true')
    conf = sub.add_parser('confirm')
    conf.add_argument('--out', required=True)
    conf.add_argument('--ledger', required=True)
    conf.add_argument('--candidate', required=True)
    conf.add_argument('--execute', action='store_true')
    pre = sub.add_parser('preflight')
    pre.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            prepare(args.public_source, args.control_source, args.out)
        elif args.command == 'run':
            print(json.dumps(screen(args.out, args.ledger, args.execute), ensure_ascii=False), flush=True)
        elif args.command == 'confirm':
            print(json.dumps(confirm(args.out, args.ledger, args.candidate, args.execute), ensure_ascii=False), flush=True)
        else:
            print(json.dumps(preflight_cli(args.out), ensure_ascii=False), flush=True)
    except (LabError, SystemExit) as error:
        if isinstance(error, LabError):
            payload = {'stopped': True, 'error': str(error), 'no_automatic_retry': True}
            if error.code:
                payload['code'] = error.code
            if error.field:
                payload['field'] = error.field
        else:
            payload = {'stopped': True, 'error': 'argument error', 'no_automatic_retry': True}
        print(json.dumps(payload, ensure_ascii=False), flush=True)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
